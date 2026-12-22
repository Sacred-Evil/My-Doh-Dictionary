# -*- coding: utf-8 -*-
"""系统操作层：PowerShell 桥接、DNS/DoH 状态探测、测速、写入。

只处理"读系统状态 / 改系统配置 / 测延迟"，不碰任何 tkinter 控件。
返回纯数据，由 UI 层决定怎么显示。

Windows 11 的 DoH 配置位于：
  HKLM\\SYSTEM\\CurrentControlSet\\Services\\Dnscache\\InterfaceSpecificParameters\\
      <InterfaceGuid>\\DohInterfaceSettings\\Doh\\<IPv4>\\{DohTemplate, DohFlags}
      ...\\Doh6\\<IPv6>\\{DohTemplate, DohFlags}
DohFlags 位：1=自动模板 2=自带模板(启用) 4=允许回退明文 8=AutoUpgrade
"""
import ctypes
import json
import locale
import socket
import subprocess
import threading
import time
import winreg

NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

DOH_ROOT = ('HKLM:\\SYSTEM\\CurrentControlSet\\Services\\Dnscache\\'
            'InterfaceSpecificParameters\\')
DOH_REG = ('SYSTEM\\CurrentControlSet\\Services\\Dnscache\\'
           'InterfaceSpecificParameters')

FLAG_AUTO = 0x1
FLAG_ENABLE = 0x2
FLAG_FALLBACK = 0x4
FLAG_KEEP_MASK = ~0x7

_GUID_CACHE = {}


def _oem_encoding():
    """PowerShell 5 把 stdout/stderr 按「控制台代码页(OEM)」编码输出。

    以前固定按 UTF-8 解码，中文系统（OEM=936）下 PS 的中文报错和中文网卡名
    都会变成乱码。这里按真实 OEM 代码页解码。
    """
    try:
        cp = ctypes.windll.kernel32.GetOEMCP()
        if cp:
            return 'cp%d' % cp
    except Exception:
        pass
    return locale.getpreferredencoding(False) or 'utf-8'


PS_ENCODING = _oem_encoding()


def _short_ps_error(text):
    """从 PowerShell 的整段报错里只留真正有用的那几行。"""
    keep = []
    for raw in text.strip().splitlines():
        ln = raw.strip()
        if not ln:
            continue
        if ln.startswith('+') or ln[:1] == '~':
            break
        if ln.startswith(('所在位置', 'At line:', '発生場所', '위치')):
            break
        keep.append(ln)
    return ' '.join(keep)[:400]


def ps(script, timeout=30):
    """执行一次 PowerShell，返回 stdout；失败抛 RuntimeError。"""
    cmd = ['powershell.exe', '-NoProfile', '-NonInteractive',
           '-ExecutionPolicy', 'Bypass', '-Command', script]
    proc = subprocess.run(cmd, capture_output=True,
                          creationflags=NO_WINDOW, timeout=timeout)
    out = proc.stdout.decode(PS_ENCODING, errors='replace')
    err = proc.stderr.decode(PS_ENCODING, errors='replace')
    if proc.returncode:
        raise RuntimeError(_short_ps_error(err or out) or 'PowerShell error')
    return out.strip()


def q(value):
    """PowerShell 单引号字符串转义。"""
    return "'" + str(value).replace("'", "''") + "'"


def adapter_guid(adapter):
    if adapter in _GUID_CACHE:
        return _GUID_CACHE[adapter]
    guid = ps("(Get-NetAdapter -Name " + q(adapter) + ").InterfaceGuid").strip()
    if guid:
        _GUID_CACHE[adapter] = guid
    return guid


def list_adapters():
    out = ps("Get-NetAdapter | Where-Object Status -eq 'Up' | "
             "Sort-Object ifIndex | Select-Object -ExpandProperty Name | ConvertTo-Json -Compress")
    data = json.loads(out) if out else []
    if isinstance(data, str):
        data = [data]
    return data or ['(default)']


def _norm_state(d):
    d = d or {}
    doh = {}
    raw = d.get('doh') or {}
    if isinstance(raw, dict):
        for ip, v in raw.items():
            if isinstance(v, dict):
                doh[str(ip)] = {'tpl': str(v.get('tpl') or ''),
                                'flags': int(v.get('flags') or 0)}
    return {
        'dns4': [str(x) for x in (d.get('dns4') or []) if x],
        'dns6': [str(x) for x in (d.get('dns6') or []) if x],
        'doh': doh,
    }


def probe_initial():
    """一次 PowerShell 调用同时拿到「Up 状态的适配器列表」和第一个适配器的 DNS/DoH 状态。

    返回 (adapters, state 或 None)；比 list_adapters + probe_state 两次冷启动快一倍。
    """
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "$ads=@(Get-NetAdapter | Where-Object Status -eq 'Up' | "
        "Sort-Object ifIndex | Select-Object -ExpandProperty Name);"
        "$state=$null;"
        "if($ads.Count -gt 0){"
        "  $na=Get-NetAdapter -Name $ads[0];"
        "  $idx=$na.ifIndex; $guid=[string]$na.InterfaceGuid;"
        "  $a=Get-DnsClientServerAddress -InterfaceIndex $idx;"
        "  $dns4=@($a|Where-Object AddressFamily -eq 2|Select-Object -ExpandProperty ServerAddresses|Where-Object{$_});"
        "  $dns6=@($a|Where-Object AddressFamily -eq 23|Select-Object -ExpandProperty ServerAddresses|Where-Object{$_});"
        "  $reg='" + DOH_ROOT + "'+$guid+'\\DohInterfaceSettings';"
        "  $doh=@{};"
        "  foreach($leaf in @('Doh','Doh6')){"
        "    $p=$reg+'\\'+$leaf;"
        "    if(Test-Path -LiteralPath $p){"
        "      Get-ChildItem -LiteralPath $p | ForEach-Object {"
        "        $pp=Get-ItemProperty -LiteralPath $_.PSPath;"
        "        $doh[$_.PSChildName]=[pscustomobject]@{tpl=[string]$pp.DohTemplate; flags=[int64]$pp.DohFlags}"
        "      }"
        "    }"
        "  }"
        "  $state=[pscustomobject]@{guid=$guid;dns4=$dns4;dns6=$dns6;doh=$doh};"
        "}"
        "[pscustomobject]@{adapters=$ads; state=$state}|ConvertTo-Json -Depth 6 -Compress"
    )
    try:
        d = json.loads(ps(script))
    except Exception:
        return ['(default)'], None
    d = d or {}
    ads = d.get('adapters') or []
    if isinstance(ads, str):
        ads = [ads]
    ads = [str(x) for x in ads if x] or ['(default)']
    st = d.get('state')
    if isinstance(st, dict) and st.get('guid'):
        _GUID_CACHE[ads[0]] = str(st.get('guid'))
    return ads, (_norm_state(st) if isinstance(st, dict) else None)


def probe_state(adapter):
    """读某适配器的当前 DNS + DoH 状态，返回归一化 dict：
    {dns4:[ip], dns6:[ip], doh:{ip: {tpl: url, flags: int}}}
    """
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "$na=Get-NetAdapter -Name " + q(adapter) + ";"
        "$idx=$na.ifIndex; $guid=[string]$na.InterfaceGuid;"
        "$a=Get-DnsClientServerAddress -InterfaceIndex $idx;"
        "$dns4=@($a|Where-Object AddressFamily -eq 2|Select-Object -ExpandProperty ServerAddresses|Where-Object{$_});"
        "$dns6=@($a|Where-Object AddressFamily -eq 23|Select-Object -ExpandProperty ServerAddresses|Where-Object{$_});"
        "$reg='" + DOH_ROOT + "'+$guid+'\\DohInterfaceSettings';"
        "$doh=@{};"
        "foreach($leaf in @('Doh','Doh6')){"
        "  $p=$reg+'\\'+$leaf;"
        "  if(Test-Path -LiteralPath $p){"
        "    Get-ChildItem -LiteralPath $p | ForEach-Object {"
        "      $pp=Get-ItemProperty -LiteralPath $_.PSPath;"
        "      $doh[$_.PSChildName]=[pscustomobject]@{tpl=[string]$pp.DohTemplate; flags=[int64]$pp.DohFlags}"
        "    }"
        "  }"
        "}"
        "[pscustomobject]@{guid=$guid;dns4=$dns4;dns6=$dns6;doh=$doh}|ConvertTo-Json -Depth 5 -Compress"
    )
    try:
        d = json.loads(ps(script))
    except Exception:
        d = {}
    if isinstance(d, dict) and d.get('guid'):
        _GUID_CACHE[adapter] = str(d.get('guid'))
    return _norm_state(d)


def set_dns(adapter, family, ips):
    """写入某网卡的 IPv4 或 IPv6 DNS 服务器。

    注意：Set-DnsClientServerAddress 没有 -AddressFamily 参数（那是
    Get-DnsClientServerAddress 的），传了会报 NamedParameterNotFound；
    它按传入地址的格式自动判断写入哪个协议族。
    """
    if not ips:
        return
    ps("Set-DnsClientServerAddress -InterfaceAlias " + q(adapter) +
       " -ServerAddresses @(" + ','.join(q(x) for x in ips) + ") -ErrorAction Stop")


def write_doh(adapter, family, ip, template=None, flags=None):
    """写某个 IP 的 DoH 模板与 DohFlags（DohFlags 是 QWORD）。"""
    leaf = 'Doh' if family == 'v4' else 'Doh6'
    guid = adapter_guid(adapter)
    key = DOH_ROOT + guid + '\\DohInterfaceSettings\\' + leaf + '\\' + ip
    script = "$k=" + q(key) + ";New-Item -Path $k -Force | Out-Null;"
    if template:
        script += ("Set-ItemProperty -LiteralPath $k -Name DohTemplate -Value " +
                   q(template) + " -Type String -Force;")
    if flags is not None:
        v = str(int(flags))
        script += ("$has=Get-ItemProperty -LiteralPath $k -Name DohFlags -ErrorAction SilentlyContinue;"
                   "if($has){Set-ItemProperty -LiteralPath $k -Name DohFlags -Value " + v + "}"
                   "else{New-ItemProperty -LiteralPath $k -Name DohFlags -Value " + v +
                   " -PropertyType QWORD | Out-Null}")
    ps(script)


def _netsh_reset(adapter, family):
    """用 netsh 只重置某一协议族的 DNS 为 DHCP（Set-DnsClientServerAddress
    没有按协议族重置的开关，-ResetServerAddresses 会把 v4+v6 一起清掉）。"""
    iface = 'ipv4' if family == 'v4' else 'ipv6'
    proc = subprocess.run(
        ['netsh', 'interface', iface, 'set', 'dnsservers',
         'name=' + adapter, 'source=dhcp'],
        capture_output=True, creationflags=NO_WINDOW, timeout=30)
    if proc.returncode:
        raw = proc.stdout or proc.stderr or b''
        # Win11 的 netsh 重定向输出是 UTF-8，旧系统是 OEM 代码页，都兜一下
        try:
            msg = raw.decode('utf-8')
        except UnicodeDecodeError:
            msg = raw.decode(PS_ENCODING, errors='replace')
        msg = ' '.join(msg.split())
        raise RuntimeError(msg or 'netsh failed (%d)' % proc.returncode)


def _reg_delete_tree(subkey):
    """递归删除 HKLM 下的一个键；不存在则忽略。"""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey, 0,
                            winreg.KEY_ALL_ACCESS) as key:
            kids = []
            i = 0
            while True:
                try:
                    kids.append(winreg.EnumKey(key, i))
                except OSError:
                    break
                i += 1
        for ch in kids:
            _reg_delete_tree(subkey + '\\' + ch)
        winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, subkey)
    except FileNotFoundError:
        pass


def reset_dns(adapter, family=None):
    """恢复自动获取 DNS（fam=None 时 v4+v6 都重置），并清理对应的 DoH 设置。"""
    fams = ['v4', 'v6'] if family is None else [family]
    leaves = ['Doh', 'Doh6'] if family is None else [('Doh' if family == 'v4' else 'Doh6')]
    for fam in fams:
        _netsh_reset(adapter, fam)
    guid = adapter_guid(adapter)
    if guid:
        for leaf in leaves:
            _reg_delete_tree(DOH_REG + '\\' + guid + '\\DohInterfaceSettings\\' + leaf)


def apply_plan(adapter, actions):
    """一次性在同一个 PowerShell 进程里执行所有写入，并回读该适配器最新状态。

    actions 列表元素：
      ('dns', 'v4'|'v6', [ip, ...])                 写入某协议族的 DNS 服务器
      ('doh', 'v4'|'v6', ip, tpl或None, flags或None) 写某 IP 的 DoH 模板与开关位

    以前每个动作单独启动一次 PowerShell（每次冷启动 0.6~1s），点「应用」会
    连续卡住好几秒；合并成一次调用后只需一次冷启动，并且放在后台线程执行，
    界面不再停顿。返回值与 probe_state 同构。
    """
    parts = ["$ErrorActionPreference='Stop';",
             "$na=Get-NetAdapter -Name " + q(adapter) + ";",
             "$idx=$na.ifIndex;$guid=[string]$na.InterfaceGuid;"]
    for act in actions:
        kind = act[0]
        if kind == 'dns':
            _, fam, ips = act
            if ips:
                parts.append(
                    "Set-DnsClientServerAddress -InterfaceAlias " + q(adapter) +
                    " -ServerAddresses @(" + ','.join(q(x) for x in ips) + ");")
        elif kind == 'doh':
            _, fam, ip, template, flags = act
            leaf = 'Doh' if fam == 'v4' else 'Doh6'
            key_expr = ("'" + DOH_ROOT + "'+$guid+'" + "\\DohInterfaceSettings\\" +
                        leaf + "\\" + str(ip).replace("'", "''") + "'")
            parts.append("$k=" + key_expr + ";New-Item -Path $k -Force | Out-Null;")
            if template:
                parts.append("Set-ItemProperty -LiteralPath $k -Name DohTemplate -Value " +
                             q(template) + " -Type String -Force;")
            if flags is not None:
                v = str(int(flags))
                parts.append(
                    "$has=Get-ItemProperty -LiteralPath $k -Name DohFlags -ErrorAction SilentlyContinue;"
                    "if($has){Set-ItemProperty -LiteralPath $k -Name DohFlags -Value " + v + "}"
                    "else{New-ItemProperty -LiteralPath $k -Name DohFlags -Value " + v +
                    " -PropertyType QWORD | Out-Null};")
    # ---- 回读最新状态（DNS + DoH），直接 DTO 化，省掉一次探测进程 ----
    parts.append(
        "$a=Get-DnsClientServerAddress -InterfaceIndex $idx;"
        "$dns4=@($a|Where-Object AddressFamily -eq 2|Select-Object -ExpandProperty ServerAddresses|Where-Object{$_});"
        "$dns6=@($a|Where-Object AddressFamily -eq 23|Select-Object -ExpandProperty ServerAddresses|Where-Object{$_});"
        "$reg='" + DOH_ROOT + "'+$guid+'\\DohInterfaceSettings';$doh=@{};"
        "foreach($leaf in @('Doh','Doh6')){"
        "  $p=$reg+'\\'+$leaf;"
        "  if(Test-Path -LiteralPath $p){"
        "    Get-ChildItem -LiteralPath $p | ForEach-Object {"
        "      $pp=Get-ItemProperty -LiteralPath $_.PSPath;"
        "      $doh[$_.PSChildName]=[pscustomobject]@{tpl=[string]$pp.DohTemplate;flags=[int64]$pp.DohFlags}"
        "    }"
        "  }"
        "}"
        "[pscustomobject]@{dns4=$dns4;dns6=$dns6;doh=$doh}|ConvertTo-Json -Depth 5 -Compress")
    return _norm_state(json.loads(ps(''.join(parts))))


def flush_cache():
    ps("Clear-DnsClientCache -ErrorAction SilentlyContinue; ipconfig /flushdns | Out-Null")


def ping_one(ip):
    """用 53 端口 DNS 查询测延迟（比 ICMP 更贴近真实 DNS 使用）。"""
    t0 = time.perf_counter()
    try:
        is_v6 = ':' in ip
        query = b"\x00\x00\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07example\x03com\x00\x00\x01\x00\x01"
        fam = socket.AF_INET6 if is_v6 else socket.AF_INET
        with socket.socket(fam, socket.SOCK_DGRAM) as s:
            s.settimeout(1.3)
            s.connect((ip, 53))
            s.send(query)
            s.recv(512)
        return (ip, round((time.perf_counter() - t0) * 1000))
    except Exception:
        return (ip, 99999)


def ping_pool(ips, max_workers=48):
    """并发测一批 IP，返回 {ip: ms}。

    用普通线程池而不是 concurrent.futures：后者会连带把 multiprocessing →
    xmlrpc → urllib → http → email → ssl 整条标准库链拉进包里，白占几 MB。
    """
    ips = list(ips)
    if not ips:
        return {}
    result = {}
    lock = threading.Lock()
    pending = list(reversed(ips))

    def worker():
        while True:
            with lock:
                if not pending:
                    return
                ip = pending.pop()
            got = ping_one(ip)
            with lock:
                result[got[0]] = got[1]

    n = max(1, min(max_workers, len(ips)))
    threads = [threading.Thread(target=worker, daemon=True) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return result


# ---------- DoH flags 计算辅助 ----------
def flags_enabled(flags):
    return bool(int(flags or 0) & (FLAG_ENABLE | FLAG_AUTO))


def flags_fallback(flags):
    return bool(int(flags or 0) & FLAG_FALLBACK)


def combine_flags(orig, enabled, fallback):
    """保留高位标志，按开关重算低 3 位（启用 / 明文回退）。"""
    base = int(orig or 0) & FLAG_KEEP_MASK
    if enabled:
        base |= FLAG_ENABLE
        if fallback:
            base |= FLAG_FALLBACK
    return base
