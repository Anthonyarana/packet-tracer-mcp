"""Generadores de configuración Cisco IOS para Packet Tracer.

Cada función devuelve una lista de líneas de comando listas para pegar en la
CLI del dispositivo, empezando desde el modo EXEC de usuario (Router>).
No dependen de la interfaz gráfica, así que se pueden probar sin Packet Tracer.
"""

from __future__ import annotations

import ipaddress
from typing import Iterable


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def ip_y_mascara(valor: str, mascara: str | None = None) -> tuple[str, str]:
    """Acepta '192.168.10.1/24' o ('192.168.10.1', '255.255.255.0')."""
    valor = valor.strip()
    if "/" in valor:
        iface = ipaddress.IPv4Interface(valor)
        return str(iface.ip), str(iface.netmask)
    if not mascara:
        raise ValueError(f"Falta la máscara para {valor} (usa formato 192.168.1.1/24)")
    mascara = mascara.strip()
    if mascara.startswith("/"):
        mascara = str(ipaddress.IPv4Network(f"0.0.0.0{mascara}").netmask)
    ipaddress.IPv4Address(valor)
    ipaddress.IPv4Address(mascara)
    return valor, mascara


def red_de(ip: str, mascara: str) -> tuple[str, str, str]:
    """Devuelve (red, mascara, wildcard)."""
    net = ipaddress.IPv4Network(f"{ip}/{mascara}", strict=False)
    return str(net.network_address), str(net.netmask), str(net.hostmask)


def _lista_vlans(vlans: Iterable[int | str]) -> str:
    return ",".join(str(v) for v in vlans)


def _inicio(hostname: str | None) -> list[str]:
    cmds = ["enable", "configure terminal"]
    if hostname:
        cmds.append(f"hostname {hostname}")
    return cmds


def _fin(guardar: bool) -> list[str]:
    cmds = ["end"]
    if guardar:
        cmds.append("copy running-config startup-config")
        cmds.append("")  # confirma "Destination filename [startup-config]?"
    return cmds


# ---------------------------------------------------------------------------
# Preparación de la CLI
# ---------------------------------------------------------------------------

def preparar_cli() -> list[str]:
    """Salta el diálogo inicial y deja la consola en EXEC privilegiado sin paginación."""
    return ["", "no", "", "enable", "terminal length 0"]


# ---------------------------------------------------------------------------
# Switch capa 2: VLANs, acceso, troncales
# ---------------------------------------------------------------------------

def config_switch_vlans(
    vlans: list[dict],
    puertos_acceso: list[dict] | None = None,
    puertos_troncales: list[dict] | None = None,
    hostname: str | None = None,
    vlan_gestion: dict | None = None,
    gateway_gestion: str | None = None,
    apagar_no_usados: str | None = None,
    encapsulacion_dot1q: bool = False,
    vtp: dict | None = None,
    guardar: bool = True,
) -> list[str]:
    """
    vlans: [{"id": 10, "nombre": "VENTAS"}, ...]
    puertos_acceso: [{"interfaces": "fa0/1-5", "vlan": 10, "voz": 150 (opcional), "portfast": true}]
    puertos_troncales: [{"interfaces": "gi0/1", "permitidas": [10,20,99], "nativa": 99}]
    vlan_gestion: {"id": 99, "ip": "192.168.99.2/24"}
    apagar_no_usados: "fa0/20-24"
    encapsulacion_dot1q: True para switches 3560/3650 (necesitan 'switchport trunk encapsulation dot1q')
    vtp: {"modo": "server|client|transparent", "dominio": "CCNA", "password": "cisco"}
    """
    c = _inicio(hostname)

    if vtp:
        if vtp.get("dominio"):
            c.append(f"vtp domain {vtp['dominio']}")
        if vtp.get("modo"):
            c.append(f"vtp mode {vtp['modo']}")
        if vtp.get("password"):
            c.append(f"vtp password {vtp['password']}")

    for v in vlans:
        c.append(f"vlan {v['id']}")
        if v.get("nombre"):
            c.append(f" name {v['nombre']}")
        c.append(" exit")

    for p in puertos_acceso or []:
        c.append(_interfaz_o_rango(p["interfaces"]))
        c.append(" switchport mode access")
        c.append(f" switchport access vlan {p['vlan']}")
        if p.get("voz"):
            c.append(f" switchport voice vlan {p['voz']}")
        if p.get("portfast"):
            c.append(" spanning-tree portfast")
        c.append(" no shutdown")
        c.append(" exit")

    for t in puertos_troncales or []:
        c.append(_interfaz_o_rango(t["interfaces"]))
        if t.get("encapsulacion_dot1q", encapsulacion_dot1q):
            c.append(" switchport trunk encapsulation dot1q")
        c.append(" switchport mode trunk")
        if t.get("nativa"):
            c.append(f" switchport trunk native vlan {t['nativa']}")
        if t.get("permitidas"):
            c.append(f" switchport trunk allowed vlan {_lista_vlans(t['permitidas'])}")
        c.append(" no shutdown")
        c.append(" exit")

    if vlan_gestion:
        ip, mask = ip_y_mascara(vlan_gestion["ip"], vlan_gestion.get("mascara"))
        c.append(f"interface vlan {vlan_gestion['id']}")
        c.append(f" ip address {ip} {mask}")
        c.append(" no shutdown")
        c.append(" exit")
    if gateway_gestion:
        c.append(f"ip default-gateway {gateway_gestion}")

    if apagar_no_usados:
        c.append(_interfaz_o_rango(apagar_no_usados))
        c.append(" shutdown")
        c.append(" exit")

    return c + _fin(guardar)


def _interfaz_o_rango(spec: str) -> str:
    spec = spec.strip()
    if "-" in spec or "," in spec:
        return f"interface range {spec}"
    return f"interface {spec}"


# ---------------------------------------------------------------------------
# Router-on-a-stick (enrutamiento inter-VLAN con subinterfaces)
# ---------------------------------------------------------------------------

def config_router_on_a_stick(
    interfaz_fisica: str,
    subinterfaces: list[dict],
    hostname: str | None = None,
    guardar: bool = True,
) -> list[str]:
    """
    interfaz_fisica: "g0/0"
    subinterfaces: [{"vlan": 10, "ip": "192.168.10.1/24", "nativa": false,
                     "helper": "192.168.1.10" (opcional), "descripcion": "..."}]
    """
    c = _inicio(hostname)
    c += [f"interface {interfaz_fisica}", " no shutdown", " exit"]
    for s in subinterfaces:
        c.append(f"interface {interfaz_fisica}.{s['vlan']}")
        if s.get("descripcion"):
            c.append(f" description {s['descripcion']}")
        nativa = " native" if s.get("nativa") else ""
        c.append(f" encapsulation dot1Q {s['vlan']}{nativa}")
        if s.get("ip"):
            ip, mask = ip_y_mascara(s["ip"], s.get("mascara"))
            c.append(f" ip address {ip} {mask}")
        if s.get("helper"):
            c.append(f" ip helper-address {s['helper']}")
        c.append(" exit")
    return c + _fin(guardar)


# ---------------------------------------------------------------------------
# Switch multicapa (SVI + ip routing)
# ---------------------------------------------------------------------------

def config_switch_capa3(
    svis: list[dict],
    hostname: str | None = None,
    vlans: list[dict] | None = None,
    puertos_ruteados: list[dict] | None = None,
    puertos_acceso: list[dict] | None = None,
    puertos_troncales: list[dict] | None = None,
    guardar: bool = True,
) -> list[str]:
    """
    svis: [{"vlan": 10, "ip": "192.168.10.1/24", "helper": "..."}]
    vlans: [{"id": 10, "nombre": "VENTAS"}] (si no se dan, se crean a partir de las SVI)
    puertos_ruteados: [{"interfaz": "g1/0/1", "ip": "10.0.0.1/30"}]
    """
    c = _inicio(hostname)
    c.append("ip routing")
    lista_vlans = vlans or [{"id": s["vlan"], "nombre": s.get("nombre")} for s in svis]
    for v in lista_vlans:
        c.append(f"vlan {v['id']}")
        if v.get("nombre"):
            c.append(f" name {v['nombre']}")
        c.append(" exit")

    for p in puertos_acceso or []:
        c += [_interfaz_o_rango(p["interfaces"]), " switchport mode access",
              f" switchport access vlan {p['vlan']}", " no shutdown", " exit"]
    for t in puertos_troncales or []:
        c += [_interfaz_o_rango(t["interfaces"]), " switchport trunk encapsulation dot1q",
              " switchport mode trunk"]
        if t.get("nativa"):
            c.append(f" switchport trunk native vlan {t['nativa']}")
        if t.get("permitidas"):
            c.append(f" switchport trunk allowed vlan {_lista_vlans(t['permitidas'])}")
        c += [" no shutdown", " exit"]

    for s in svis:
        ip, mask = ip_y_mascara(s["ip"], s.get("mascara"))
        c.append(f"interface vlan {s['vlan']}")
        c.append(f" ip address {ip} {mask}")
        if s.get("helper"):
            c.append(f" ip helper-address {s['helper']}")
        c.append(" no shutdown")
        c.append(" exit")

    for p in puertos_ruteados or []:
        ip, mask = ip_y_mascara(p["ip"], p.get("mascara"))
        c += [f"interface {p['interfaz']}", " no switchport",
              f" ip address {ip} {mask}", " no shutdown", " exit"]
    return c + _fin(guardar)


# ---------------------------------------------------------------------------
# Interfaces de router (WAN / LAN sin VLAN)
# ---------------------------------------------------------------------------

def config_interfaces_router(
    interfaces: list[dict],
    hostname: str | None = None,
    guardar: bool = True,
) -> list[str]:
    """interfaces: [{"interfaz": "s0/0/0", "ip": "10.0.0.1/30", "clock_rate": 64000, "descripcion": "..."}]"""
    c = _inicio(hostname)
    for i in interfaces:
        c.append(f"interface {i['interfaz']}")
        if i.get("descripcion"):
            c.append(f" description {i['descripcion']}")
        if i.get("ip"):
            ip, mask = ip_y_mascara(i["ip"], i.get("mascara"))
            c.append(f" ip address {ip} {mask}")
        if i.get("clock_rate"):
            c.append(f" clock rate {i['clock_rate']}")
        c.append(" no shutdown")
        c.append(" exit")
    return c + _fin(guardar)


# ---------------------------------------------------------------------------
# DHCP
# ---------------------------------------------------------------------------

def config_dhcp(
    pools: list[dict],
    hostname: str | None = None,
    guardar: bool = True,
) -> list[str]:
    """
    pools: [{"nombre": "VLAN10", "red": "192.168.10.0/24", "gateway": "192.168.10.1",
             "dns": "8.8.8.8", "excluir": ["192.168.10.1", "192.168.10.10"]}]
    'excluir' puede ser una IP o [inicio, fin].
    """
    c = _inicio(hostname)
    for p in pools:
        exc = p.get("excluir")
        if exc:
            if isinstance(exc, str):
                exc = [exc]
            c.append(f"ip dhcp excluded-address {' '.join(exc)}")
    for p in pools:
        net = ipaddress.IPv4Network(p["red"], strict=False)
        c.append(f"ip dhcp pool {p['nombre']}")
        c.append(f" network {net.network_address} {net.netmask}")
        if p.get("gateway"):
            c.append(f" default-router {p['gateway']}")
        if p.get("dns"):
            c.append(f" dns-server {p['dns']}")
        if p.get("dominio"):
            c.append(f" domain-name {p['dominio']}")
        c.append(" exit")
    return c + _fin(guardar)


# ---------------------------------------------------------------------------
# Enrutamiento
# ---------------------------------------------------------------------------

def config_enrutamiento(
    tipo: str,
    hostname: str | None = None,
    rutas_estaticas: list[dict] | None = None,
    redes: list[str] | None = None,
    proceso: int = 1,
    area: int = 0,
    router_id: str | None = None,
    pasivas: list[str] | None = None,
    ruta_por_defecto: str | None = None,
    propagar_defecto: bool = False,
    guardar: bool = True,
) -> list[str]:
    """
    tipo: "estatica" | "ospf" | "rip" | "eigrp"
    rutas_estaticas: [{"red": "192.168.20.0/24", "siguiente_salto": "10.0.0.2"}]
    redes: ["192.168.10.0/24", "10.0.0.0/30"] (para OSPF/RIP/EIGRP)
    ruta_por_defecto: IP de siguiente salto o interfaz para 0.0.0.0/0
    """
    tipo = tipo.lower().replace("á", "a")
    c = _inicio(hostname)

    for r in rutas_estaticas or []:
        net = ipaddress.IPv4Network(r["red"], strict=False)
        c.append(f"ip route {net.network_address} {net.netmask} {r['siguiente_salto']}")
    if ruta_por_defecto:
        c.append(f"ip route 0.0.0.0 0.0.0.0 {ruta_por_defecto}")

    if tipo == "ospf":
        c.append(f"router ospf {proceso}")
        if router_id:
            c.append(f" router-id {router_id}")
        for r in redes or []:
            net = ipaddress.IPv4Network(r, strict=False)
            c.append(f" network {net.network_address} {net.hostmask} area {area}")
        for p in pasivas or []:
            c.append(f" passive-interface {p}")
        if propagar_defecto:
            c.append(" default-information originate")
        c.append(" exit")
    elif tipo == "rip":
        c += ["router rip", " version 2", " no auto-summary"]
        for r in redes or []:
            net = ipaddress.IPv4Network(r, strict=False)
            c.append(f" network {net.network_address}")
        for p in pasivas or []:
            c.append(f" passive-interface {p}")
        if propagar_defecto:
            c.append(" default-information originate")
        c.append(" exit")
    elif tipo == "eigrp":
        c += [f"router eigrp {proceso}", " no auto-summary"]
        for r in redes or []:
            net = ipaddress.IPv4Network(r, strict=False)
            c.append(f" network {net.network_address} {net.hostmask}")
        for p in pasivas or []:
            c.append(f" passive-interface {p}")
        c.append(" exit")
    elif tipo not in ("estatica", "static"):
        raise ValueError("tipo debe ser estatica, ospf, rip o eigrp")
    return c + _fin(guardar)


# ---------------------------------------------------------------------------
# Configuración básica y seguridad
# ---------------------------------------------------------------------------

def config_basica(
    hostname: str,
    enable_secret: str | None = None,
    password_consola: str | None = None,
    password_vty: str | None = None,
    banner: str | None = None,
    cifrar_passwords: bool = True,
    ssh: dict | None = None,
    sin_dns_lookup: bool = True,
    guardar: bool = True,
) -> list[str]:
    """ssh: {"dominio": "cisco.com", "usuario": "admin", "password": "cisco", "bits": 1024}"""
    c = _inicio(hostname)
    if sin_dns_lookup:
        c.append("no ip domain-lookup")
    if enable_secret:
        c.append(f"enable secret {enable_secret}")
    if password_consola:
        c += ["line console 0", f" password {password_consola}", " login",
              " logging synchronous", " exit"]
    if ssh:
        c.append(f"ip domain-name {ssh.get('dominio', 'cisco.com')}")
        c.append(f"username {ssh.get('usuario', 'admin')} secret {ssh.get('password', 'cisco')}")
        c.append(f"crypto key generate rsa general-keys modulus {ssh.get('bits', 1024)}")
        c.append("ip ssh version 2")
        c += ["line vty 0 15", " transport input ssh", " login local", " exit"]
    elif password_vty:
        c += ["line vty 0 15", f" password {password_vty}", " login", " exit"]
    if banner:
        c.append(f"banner motd #{banner}#")
    if cifrar_passwords:
        c.append("service password-encryption")
    return c + _fin(guardar)


# ---------------------------------------------------------------------------
# PCs (Command Prompt del escritorio de la PC en Packet Tracer)
# ---------------------------------------------------------------------------

def comandos_pc(ip: str | None = None, gateway: str | None = None,
                dhcp: bool = False, ping_a: list[str] | None = None) -> list[str]:
    """Comandos para el 'Command Prompt' de una PC de Packet Tracer."""
    c: list[str] = []
    if dhcp:
        c.append("ipconfig /renew")
    elif ip:
        addr, mask = ip_y_mascara(ip)
        c.append(f"ipconfig {addr} {mask} {gateway}" if gateway else f"ipconfig {addr} {mask}")
    c.append("ipconfig")
    for destino in ping_a or []:
        c.append(f"ping {destino}")
    return c


# ---------------------------------------------------------------------------
# Verificación
# ---------------------------------------------------------------------------

VERIFICACION = {
    "switch": ["show vlan brief", "show interfaces trunk", "show ip interface brief"],
    "router": ["show ip interface brief", "show ip route", "show running-config"],
    "switch_capa3": ["show vlan brief", "show ip interface brief", "show ip route",
                     "show interfaces trunk"],
    "dhcp": ["show ip dhcp binding", "show ip dhcp pool"],
    "ospf": ["show ip ospf neighbor", "show ip route ospf", "show ip protocols"],
    "vtp": ["show vtp status"],
}


def comandos_verificacion(tipo: str) -> list[str]:
    return list(VERIFICACION.get(tipo, VERIFICACION["router"]))
