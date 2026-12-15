# -*- coding: utf-8 -*-
"""TFTP / DHCP 服务控制与实时状态。"""

from fastapi import APIRouter, Request

router = APIRouter(prefix='/api/services', tags=['services'])


@router.get('')
def services(request: Request):
    return request.app.state.ztp.status()


@router.post('/tftp/start')
def tftp_start(request: Request, body: dict = None):
    port = (body or {}).get('port')
    return request.app.state.ztp.start_tftp(port)


@router.post('/tftp/stop')
def tftp_stop(request: Request):
    return request.app.state.ztp.stop_tftp()


@router.post('/dhcp/start')
def dhcp_start(request: Request):
    return request.app.state.ztp.start_dhcp()


@router.post('/dhcp/stop')
def dhcp_stop(request: Request):
    return request.app.state.ztp.stop_dhcp()


@router.get('/dhcp/leases')
def dhcp_leases(request: Request):
    st = request.app.state.ztp
    ip2s = st.dhcp._int2ip
    leases = [{'mac': mac, 'ip': ip2s(ip), 'state': 'ack'}
              for mac, ip in (st.dhcp.leases or {}).items()]
    offered = [{'mac': mac, 'ip': ip2s(ip), 'state': 'offer'}
               for mac, ip in (st.dhcp.offered or {}).items()]
    return {'leases': leases + offered, 'lease_time': st.dhcp.lease_time,
            'while_running': bool(st.dhcp.running)}


@router.put('/dhcp')
def dhcp_config(request: Request, body: dict):
    return request.app.state.ztp.update_dhcp_config(body)
