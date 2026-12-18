"""Geometry helpers for the standalone CAD generators."""

import math


def _regular_quadratic_patch(net):
    """Rectangular, equally spaced net with one displaced interior pole."""
    if len(net)!=3 or any(len(row)!=3 for row in net):
        return False
    origin=net[0][0]
    dx=tuple(x-y for x,y in zip(net[1][0],origin))
    dy=tuple(x-y for x,y in zip(net[0][1],origin))
    if min(math.hypot(*dx),math.hypot(*dy))<1e-8 or abs(sum(x*y for x,y in zip(dx,dy)))>1e-8:
        return False
    for i,row in enumerate(net):
        for j,p in enumerate(row):
            offset=tuple(x-o-i*u-j*v for x,o,u,v in zip(p,origin,dx,dy))
            if i==j==1:
                if max(map(abs,offset))<1e-8 or any(abs(sum(x*y for x,y in zip(offset,a)))>1e-8 for a in (dx,dy)):
                    return False
            elif max(map(abs,offset))>1e-8:
                return False
    return True


def _quadratic_sections(net, intervals=2):
    """Isoparametric rows of a biquadratic polynomial patch."""
    a,b,c = net
    for i in range(intervals+1):
        t = (1-math.cos(math.pi*i/intervals))/2
        yield [tuple((1-t)**2*x + 2*t*(1-t)*y + t*t*z for x,y,z in zip(p,q,r))
               for p,q,r in zip(a,b,c)]


def _edited_rectangle(inputs, nodes, sketch):
    """Identify a free, axis-aligned profile after a horizontal trim or extension."""
    current = inputs
    while current:
        ref = current[0]
        node = nodes.get(ref['node_id'] if isinstance(ref, dict) else ref, {})
        op = node.get('op', '')
        if op in ('trim_rsketch', 'extend_rsketch'):
            break
        if not op.startswith('add_'):
            return None
        current = node.get('inputs')
    else:
        return None
    if any(c['kind'] != 'point_on' for c in sketch.get('constraints') or ()):
        return None
    points = {e['id']: (e['x'], e['y']) for e in sketch['entities'] if e['kind'] == 'point'}
    lines = [e for e in sketch['entities'] if e['kind'] != 'point' and not e.get('construction')]
    if len(lines) != 4 or any(e['kind'] != 'line' for e in lines):
        return None
    if op=='extend_rsketch' and lines[0]['id'] != node['params']['entity']:
        return None
    for line, following in zip(lines, lines[1:]+lines[:1]):
        if line['end'] != following['start']:
            return None
    (x,y),(r,y1),(r1,t),(x1,t1) = [points[e['start']] for e in lines]
    if x == x1 and y == y1 and r == r1 and t == t1 and x < r and y < t:
        return r-x
    return None
