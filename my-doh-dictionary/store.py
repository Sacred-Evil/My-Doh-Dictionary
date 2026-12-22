# -*- coding: utf-8 -*-
"""DNS / DoH 数据仓库（v0.1.1：DNS 按「每个 IP 一条」拆分管理）。

把「内置库 + 用户添加 + 用户隐藏」合并成一份可用列表，
用户的所有增删都持久化到 data/library.json（不污染内置 dns_lib.py）。

- DNS：内置库按 IP 展开，每个 IP 是独立条目（可单独移除 / 恢复默认）；
       自定义添加也按 IP 存储：[[region, name, ip, family], ...]
- DoH：与 DNS 分开管理，内置来自 dns_lib 的服务商模板，自定义存：
       [[region, name, url], ...]
"""
import os

import paths
from dns_lib import LIB, is_domain_url, is_ip


def _fam(ip):
    return 'v6' if ':' in ip else 'v4'


def _builtin_ips(name):
    """某内置服务商名下的全部 IP。"""
    out = []
    for e in LIB:
        if e[1] == name:
            out.extend(e[2])
            out.extend(e[3])
    return out


class Library:
    def __init__(self):
        self.dns_added = []    # [[region, name, ip, family]]
        self.doh_added = []    # [[region, name, url]]
        self.dns_hidden = []   # [ip]
        self.doh_hidden = []   # [url]
        self.load()

    # ---------- 持久化 ----------
    def load(self):
        data = paths.load_json(paths.LIBRARY, None)
        if isinstance(data, dict):
            self._from_dict(data)
            return
        # 兼容旧版 data/custom.json 里的自定义 DNS（组格式）
        old = paths.load_json(os.path.join(paths.DATA, 'custom.json'), None)
        if isinstance(old, list):
            self._from_dict({'dns_added': old})

    def _from_dict(self, data):
        # ---- DNS 自定义：新格式按 IP，旧格式按服务商展开 ----
        for x in data.get('dns_added', []):
            if not isinstance(x, (list, tuple)):
                continue
            reg, name = (x[0] or '--'), (x[1] or 'Custom')
            if len(x) >= 4 and isinstance(x[2], str) and x[3] in ('v4', 'v6'):
                if is_ip(x[2]):
                    self.dns_added.append([reg, name, x[2], x[3]])
            elif len(x) >= 5 and isinstance(x[2], (list, tuple)):
                for ip in list(x[2]) + list(x[3]):
                    if is_ip(ip):
                        self.dns_added.append([reg, name, ip, _fam(ip)])
                # 旧格式里挂在 DNS 上的 DoH 迁移到 DoH 列表
                for u in (x[4] or []):
                    if is_domain_url(u) and not any(d[2] == u for d in self.doh_added):
                        self.doh_added.append([reg, name, u])
        # ---- DNS 隐藏：新格式存 IP；旧格式存服务商名 → 展开成该服务商全部 IP ----
        for hid in data.get('dns_hidden', []):
            if not isinstance(hid, str):
                continue
            if is_ip(hid):
                if hid not in self.dns_hidden:
                    self.dns_hidden.append(hid)
            else:
                for ip in _builtin_ips(hid):
                    if ip not in self.dns_hidden:
                        self.dns_hidden.append(ip)
        # ---- DoH ----
        for x in data.get('doh_added', []):
            if isinstance(x, (list, tuple)) and len(x) >= 3 and is_domain_url(x[2]):
                if not any(d[2] == x[2] for d in self.doh_added):
                    self.doh_added.append([x[0] or '--', x[1] or 'Custom', x[2]])
        self.doh_hidden = [u for u in data.get('doh_hidden', []) if isinstance(u, str)]
        # 去重
        seen = set()
        self.dns_hidden = [ip for ip in self.dns_hidden if not (ip in seen or seen.add(ip))]

    def save(self):
        paths.save_json(paths.LIBRARY, {
            'version': 2,
            'dns_added': self.dns_added,
            'doh_added': self.doh_added,
            'dns_hidden': self.dns_hidden,
            'doh_hidden': self.doh_hidden,
        })

    # ---------- DNS ----------
    def _builtin_rows(self):
        """内置库按 IP 展开：[{region, name, ip, family, custom, hidden}]"""
        hidden = set(self.dns_hidden)
        out = []
        for reg, name, v4, v6, _doh, _dot in LIB:
            for ip in list(v4) + list(v6):
                out.append({'region': reg, 'name': name, 'ip': ip,
                            'family': _fam(ip), 'custom': False,
                            'hidden': ip in hidden})
        for reg, name, ip, fam in self.dns_added:
            out.append({'region': reg or '--', 'name': name, 'ip': ip,
                        'family': fam if fam in ('v4', 'v6') else _fam(ip),
                        'custom': True, 'hidden': False})
        return out

    def dns_rows(self):
        """可见的 DNS 条目（每个 IP 一条），给设置页列表用。"""
        return [r for r in self._builtin_rows() if not r['hidden']]

    def all_dns_ips(self):
        return [r['ip'] for r in self._builtin_rows()]

    def dns_entries(self):
        """兼容主界面旧接口：[(region, name, v4, v6, doh, dot), ...]，每条只含一个 IP。"""
        out = []
        for r in self.dns_rows():
            if r['family'] == 'v4':
                out.append((r['region'], r['name'], [r['ip']], [], [], []))
            else:
                out.append((r['region'], r['name'], [], [r['ip']], [], []))
        return out

    def find(self, ip):
        for r in self.dns_rows():
            if r['ip'] == ip:
                return r['region'], r['name']
        return '--', 'Custom'

    def dns_is_custom(self, ip):
        return any(e[2] == ip for e in self.dns_added)

    def add_dns(self, region, name, v4=None, v6=None, doh=None):
        """按 IP 逐个入库：v4 / v6 里的每个地址各生成一条独立条目。返回新增数量。"""
        name = (name or '').strip()
        region = (region or '--').strip().upper() or '--'
        if not name:
            raise ValueError('name required')
        ips = [str(ip).strip() for ip in (list(v4 or []) + list(v6 or [])) if str(ip).strip()]
        if not ips:
            raise ValueError('no ip')
        rows = self.dns_rows()
        visible = {r['ip'] for r in rows}
        builtin = set()
        for e in LIB:
            builtin.update(e[2])
            builtin.update(e[3])
        uniq, seen = [], set()
        for ip in ips:
            if ip not in seen:
                seen.add(ip)
                uniq.append(ip)
        # 先整体校验，避免中途报错留下半截修改
        for ip in uniq:
            if ip in visible:
                raise ValueError(ip)          # 已存在（可见），交给界面提示
        added = 0
        for ip in uniq:
            if ip in builtin:
                # 之前被隐藏的内置 IP：重新显示即可
                self.dns_hidden = [h for h in self.dns_hidden if h != ip]
            else:
                self.dns_added.append([region, name, ip, _fam(ip)])
                added += 1
        # 兼容旧调用：顺带关联的 DoH 模板并入 DoH 列表
        for u in (doh or []):
            u = (u or '').strip()
            if is_domain_url(u) and not any(d[2] == u for d in self.doh_added):
                self.doh_added.append([region, name, u])
        self.save()
        return added

    def remove_dns(self, ip):
        """移除一个 IP：自定义条目直接删掉，内置条目记入隐藏列表（可恢复默认）。"""
        if self.dns_is_custom(ip):
            self.dns_added = [e for e in self.dns_added if e[2] != ip]
        elif ip not in self.dns_hidden and ip in self.all_dns_ips():
            self.dns_hidden.append(ip)
        self.save()

    # ---------- DoH ----------
    def doh_entries(self):
        """DoH 列表：[{region, name, url, custom}]，只含域名型模板。"""
        out, seen = [], set()
        for reg, name, _v4, _v6, doh, _dot in LIB:
            for url in doh:
                if not is_domain_url(url) or url in seen or url in self.doh_hidden:
                    continue
                seen.add(url)
                out.append({'region': reg, 'name': name, 'url': url, 'custom': False})
        for item in self.doh_added:
            reg, name, url = item[0], item[1], item[2]
            if not is_domain_url(url) or url in seen or url in self.doh_hidden:
                continue
            seen.add(url)
            out.append({'region': reg or '--', 'name': name or 'Custom',
                        'url': url, 'custom': True})
        return out

    def doh_is_custom(self, url):
        return any(x[2] == url for x in self.doh_added)

    def add_doh(self, region, name, url):
        url = (url or '').strip()
        if not is_domain_url(url):
            raise ValueError('doh must be https:// + domain')
        if any(e['url'] == url for e in self.doh_entries()):
            raise ValueError('doh exists')
        self.doh_added.append([(region or '--').strip().upper() or '--',
                               (name or 'Custom').strip() or 'Custom', url])
        self.doh_hidden = [u for u in self.doh_hidden if u != url]
        self.save()

    def remove_doh(self, url):
        if self.doh_is_custom(url):
            self.doh_added = [x for x in self.doh_added if x[2] != url]
        elif url not in self.doh_hidden:
            self.doh_hidden.append(url)
        self.save()

    # ---------- 其他 ----------
    def restore_defaults(self):
        self.dns_hidden = []
        self.doh_hidden = []
        self.save()

    def doh_for_dns(self, region, name):
        """按服务商匹配一个默认的 DoH 域名模板。"""
        for e in self.doh_entries():
            if e['region'] == region and e['name'] == name:
                return e['url']
        return ''
