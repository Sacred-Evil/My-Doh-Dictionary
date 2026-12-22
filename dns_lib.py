# -*- coding: utf-8 -*-
"""内置 DNS / DoH 库（整理自各服务商公开的 DNS 服务地址）。

每条 = (region, name, ipv4[], ipv6[], doh[], dot[])；
已排除重复或意义不大的条目，归属地用地区缩写。
DoH 只保留域名型模板（如 https://dns.alidns.com/dns-query），不带裸 IP 的模板。
"""
import ipaddress
import re

LIB = [
    ('US', 'Google', ['8.8.8.8', '8.8.4.4'],
     ['2001:4860:4860::8888', '2001:4860:4860::8844'],
     ['https://dns.google/dns-query'],
     ['dns.google', '8.8.8.8', '8.8.4.4']),
    ('US', 'Cloudflare', ['1.1.1.1', '1.0.0.1'],
     ['2606:4700:4700::1111', '2606:4700:4700::1001'],
     ['https://cloudflare-dns.com/dns-query'],
     ['1.1.1.1', '1.0.0.1', '1dot1dot1dot1.cloudflare-dns.com', 'cloudflare-dns.com', 'one.one.one.one']),
    ('CN', 'AliDNS', ['223.5.5.5', '223.6.6.6'],
     ['2400:3200::1', '2400:3200:baba::1'],
     ['https://dns.alidns.com/dns-query'],
     ['dns.alidns.com', '223.5.5.5', '223.6.6.6']),
    ('CN', 'DNSPod', ['119.29.29.29', '1.12.12.12'], ['2402:4e00::'],
     ['https://doh.pub/dns-query', 'https://sm2.doh.pub/dns-query'],
     ['dot.pub', '1.12.12.12', '120.53.53.53']),
    ('CN', 'Baidu', ['180.76.76.76'], ['2400:da00::6666'], [], []),
    ('CN', '360', ['101.226.4.6', '218.30.118.6', '123.125.81.6', '140.207.198.6'],
     [], ['https://doh.360.cn'], ['dot.360.cn']),
    ('CN', 'CNNIC', ['1.2.4.8', '210.2.4.8'], ['2001:dc7:1000::1'], [], []),
    ('TW', 'Quad101', ['101.101.101.101', '101.102.103.104'],
     ['2001:de4::101', '2001:de4::102'], ['https://dns.twnic.tw/dns-query'], []),
    ('DE', 'DNS.SB', ['185.222.222.222', '45.11.45.11'], ['2a09::', '2a11::'],
     ['https://doh.sb/dns-query', 'https://doh.dns.sb/dns-query',
      'https://hk-hkg.doh.sb/dns-query'],
     ['dot.sb', '185.222.222.222', '45.11.45.11']),
    ('RU', 'AdGuard',
     ['94.140.14.14', '94.140.15.15', '94.140.14.140', '94.140.14.141', '94.140.14.15', '94.140.15.16'],
     [],
     ['https://dns.adguard.com/dns-query', 'https://dns-family.adguard.com/dns-query',
      'https://dns-unfiltered.adguard.com/dns-query'],
     ['dns.adguard.com', 'dns-family.adguard.com', 'dns-unfiltered.adguard.com']),
    ('US', 'OpenDNS',
     ['208.67.222.222', '208.67.220.220', '208.67.222.123', '208.67.220.123'],
     ['2620:0:ccc::2', '2620:0:ccd::2'],
     ['https://doh.opendns.com/dns-query', 'https://doh.familyshield.opendns.com/dns-query'],
     ['dns.umbrella.com']),
    ('US', 'Quad9',
     ['9.9.9.9', '149.112.112.112', '9.9.9.10', '149.112.112.10', '9.9.9.11', '149.112.112.11'],
     ['2620:fe::fe', '2620:fe::fe:9', '2620:fe::10', '2620:fe::fe:10', '2620:fe::11', '2620:fe::fe:11'],
     ['https://dns.quad9.net/dns-query', 'https://dns10.quad9.net/dns-query',
      'https://dns11.quad9.net/dns-query'],
     ['dns.quad9.net', 'dns10.quad9.net', 'dns11.quad9.net']),
    ('KR', 'ChungAng', ['168.126.63.1', '168.126.63.2'], [], [], []),
    ('JP', 'NTT', ['129.250.250.250'], ['2001:db8:250::250'],
     ['https://doh.ntt.net/dns-query'], ['129.250.250.250']),
    ('JP', 'Sakura', ['61.211.224.2', '61.211.224.3'], [], [], []),
    ('JP', 'Sakura2', ['210.224.163.3', '210.224.163.4'], [], [], []),
    ('JP', 'Fukuoka', ['133.242.0.3', '133.242.0.4'], [], [], []),
    ('JP', 'SquareEnix', ['202.67.53.95', '202.67.53.96'], [], [], []),
    ('HK', 'HKNet', ['202.67.240.222', '202.67.240.221'], [], [], []),
    ('MO', 'CTM', ['202.175.3.8', '202.175.3.3'], [], [], []),
    ('RU', 'Yandex', ['77.88.8.1', '77.88.8.8'], [], [], []),
    ('FR', 'FDN', ['80.67.169.12', '80.67.169.40'], [], [], []),
]


def short_url(url):
    """把 DoH URL 压成可读的 host 片段。"""
    if not url:
        return ''
    s = re.sub(r'^https?://', '', url)
    s = s.replace('/dns-query', '').rstrip('/')
    return s


def url_host(url):
    """提取 URL 的主机名。"""
    s = re.sub(r'^https?://', '', (url or '').strip())
    return s.split('/')[0].split(':')[0].lower()


def is_ip(value):
    try:
        ipaddress.ip_address(value)
        return True
    except Exception:
        return False


def is_domain_url(url):
    """DoH 只接受 https:// + 域名主机（拒绝裸 IP）。"""
    if not (url or '').lower().startswith('https://'):
        return False
    host = url_host(url)
    return bool(host) and not is_ip(host)


def build_region_map(entries):
    """ip -> (region, name)，供选项显示归属。"""
    m = {}
    for reg, name, v4, v6, _doh, _dot in entries:
        for ip in v4 + v6:
            m.setdefault(ip, (reg, name))
    return m
