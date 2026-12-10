from pt_mcp import generadores as g


def test_switch_vlans():
    c = g.config_switch_vlans(
        vlans=[{"id": 10, "nombre": "VENTAS"}, {"id": 20, "nombre": "RRHH"}, {"id": 99, "nombre": "GESTION"}],
        puertos_acceso=[{"interfaces": "fa0/1-10", "vlan": 10}, {"interfaces": "fa0/11", "vlan": 20}],
        puertos_troncales=[{"interfaces": "gi0/1", "permitidas": [10, 20, 99], "nativa": 99}],
        hostname="S1",
        vlan_gestion={"id": 99, "ip": "192.168.99.11/24"},
        gateway_gestion="192.168.99.1",
    )
    assert c[:3] == ["enable", "configure terminal", "hostname S1"]
    assert "interface range fa0/1-10" in c
    assert "interface fa0/11" in c
    assert " switchport trunk allowed vlan 10,20,99" in c
    assert " ip address 192.168.99.11 255.255.255.0" in c
    assert c[-3:] == ["end", "copy running-config startup-config", ""]


def test_router_on_a_stick():
    c = g.config_router_on_a_stick("g0/0", [
        {"vlan": 10, "ip": "192.168.10.1/24"},
        {"vlan": 99, "ip": "192.168.99.1/24", "nativa": True},
    ], hostname="R1", guardar=False)
    assert "interface g0/0.10" in c
    assert " encapsulation dot1Q 10" in c
    assert " encapsulation dot1Q 99 native" in c
    assert c[-1] == "end"


def test_capa3_y_dhcp():
    c = g.config_switch_capa3([{"vlan": 10, "ip": "192.168.10.1/24"}], hostname="MLS1")
    assert "ip routing" in c and "interface vlan 10" in c
    d = g.config_dhcp([{"nombre": "V10", "red": "192.168.10.0/24", "gateway": "192.168.10.1",
                        "excluir": ["192.168.10.1", "192.168.10.10"]}])
    assert "ip dhcp excluded-address 192.168.10.1 192.168.10.10" in d
    assert " network 192.168.10.0 255.255.255.0" in d


def test_ospf_estatica():
    c = g.config_enrutamiento("ospf", redes=["192.168.10.0/24", "10.0.0.0/30"], router_id="1.1.1.1")
    assert " network 10.0.0.0 0.0.0.3 area 0" in c
    s = g.config_enrutamiento("estatica", rutas_estaticas=[{"red": "192.168.20.0/24", "siguiente_salto": "10.0.0.2"}])
    assert "ip route 192.168.20.0 255.255.255.0 10.0.0.2" in s


def test_pc():
    assert g.comandos_pc("192.168.10.10/24", "192.168.10.1", ping_a=["192.168.20.10"]) == [
        "ipconfig 192.168.10.10 255.255.255.0 192.168.10.1", "ipconfig", "ping 192.168.20.10"]
