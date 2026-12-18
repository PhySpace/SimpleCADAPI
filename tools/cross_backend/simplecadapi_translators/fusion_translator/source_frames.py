"""Recover source dependencies lost when the recorder materializes floats."""
import ast
import hashlib
import math
from pathlib import Path


def _rotation(node, variables, angles):
    plane = next((k.value for k in node.keywords if k.arg=="plane"),None)
    if not isinstance(plane,ast.Dict):
        return
    fields = {key.value:value for key,value in zip(plane.keys,plane.values) if isinstance(key,ast.Constant)}
    x,y = fields.get("x_axis"),fields.get("y_axis")
    if not isinstance(x,(ast.Tuple,ast.List)) or not isinstance(y,(ast.Tuple,ast.List)):
        return
    if len(x.elts)!=3 or len(y.elts)!=3:
        return
    cosine,sine,_ = x.elts
    if not isinstance(cosine,ast.Call) or not isinstance(sine,ast.Call) or len(cosine.args)!=1:
        return
    angle = ast.unparse(cosine.args[0])
    if (ast.unparse(cosine.func),ast.unparse(sine.func))!=("math.cos","math.sin"):
        return
    if ast.unparse(sine)!=f"math.sin({angle})" or ast.unparse(y.elts[0])!=f"-math.sin({angle})" or ast.unparse(y.elts[1])!=ast.unparse(cosine):
        return
    return variables.get(angles.get(angle))


def recover_rotations(manifest):
    """Only accept a reproducible AST dependency with matching source hash and frame."""
    graph = manifest.get("graph",{})
    candidates = {n["source"]["line"]:n for n in graph.get("nodes",[]) if n["op"]=="make_sketch_rsketch"
                  and "math.cos" in (n.get("source") or {}).get("call_text","")}
    if not candidates or not manifest.get("source"):
        return {}
    source = Path(manifest["source"])
    if not source.is_file():
        return {}
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=manifest.get("source_sha256"):
        return {}
    tree = ast.parse(raw)
    variables, rotations = {}, {}
    for n in ast.walk(tree):
        if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and isinstance(n.value,ast.Call):
            call=n.value
            if ast.unparse(call.func).endswith(".var") and len(call.args)>=2 and any(k.arg=="unit" and ast.literal_eval(k.value)=="deg" for k in call.keywords if isinstance(k.value,ast.Constant)):
                if all(isinstance(x,ast.Constant) for x in call.args[:2]):
                    variables[n.targets[0].id]=(call.args[0].value,float(call.args[1].value))
    for func in (n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)):
        angles={}
        for n in func.body:
            if not isinstance(n,ast.Assign) or not isinstance(n.targets[0],ast.Name):
                continue
            expr=ast.unparse(n.value)
            for var in variables:
                if expr in (f"{var} * math.pi / 180.0", f"{var} * math.pi / 180", f"math.radians({var})"):
                    angles[n.targets[0].id]=var
            if n.lineno not in candidates or not isinstance(n.value,ast.Call):
                continue
            dependency = _rotation(n.value,variables,angles)
            if not dependency:
                continue
            name,value = dependency
            sketch = candidates[n.lineno]["params"]
            angle = math.radians(value)
            c,s = math.cos(angle),math.sin(angle)
            plane=sketch["plane"]
            if (math.dist(plane['x_axis'],[c,s,0])<1e-10 and math.dist(plane['y_axis'],[-s,c,0])<1e-10):
                rotations[sketch["sketch_id"]]=dict(name=name,default=value,unit="deg",kind="var",expr_id="frame_"+name)
    return rotations


def _loop_bindings(manifest):
    graph = manifest.get("graph",{}).get("nodes",[])
    expressions = manifest.get("expression_graph",{}).get("nodes",[])
    candidates = {}
    for node in graph:
        if node["op"]=="make_box_rsolid" and not node.get("param_exprs") and node.get("source"):
            candidates.setdefault(node["source"]["line"],[]).append(node)
    if not manifest.get("source") or not any(len(v)>1 for v in candidates.values()):
        return
    source = Path(manifest["source"])
    if not source.is_file():
        return
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=manifest.get("source_sha256"):
        return
    tree = ast.parse(raw)
    variables = {}
    for stmt in ast.walk(tree):
        if not isinstance(stmt,ast.Assign) or not isinstance(stmt.targets[0],ast.Name):
            continue
        call = stmt.value
        if not isinstance(call,ast.Call) or not ast.unparse(call.func).endswith(".var") or len(call.args)<2:
            continue
        if not any(k.arg=="unit" and isinstance(k.value,ast.Constant) and k.value.value=="mm" for k in call.keywords):
            continue
        try:
            name, value = [ast.literal_eval(a) for a in call.args[:2]]
        except ValueError:
            continue
        variables[stmt.targets[0].id] = dict(kind="var",expr_id="src_"+name,name=name,default=value,unit="mm")

    # Literal (start, width) pairs can be matched without executing arbitrary user code.
    refs = {row["name"]:row for row in expressions if row["kind"]=="var"}
    for loop in (n for n in ast.walk(tree) if isinstance(n,ast.For)):
        if not isinstance(loop.target,ast.Tuple) or not isinstance(loop.iter,(ast.Tuple,ast.List)):
            continue
        if len(loop.target.elts)!=2 or not all(isinstance(t,ast.Name) for t in loop.target.elts):
            continue
        x,width = [v.id for v in loop.target.elts]
        for call in (n for n in ast.walk(loop) if isinstance(n,ast.Call) and n.lineno in candidates):
            items = candidates[call.lineno]
            kwargs = {k.arg:k.value for k in call.keywords}
            xyz = kwargs.get("bottom_face_center")
            if (not isinstance(xyz,(ast.Tuple,ast.List)) or "width" not in kwargs
                    or ast.unparse(kwargs["width"])!=width or len(items)!=len(loop.iter.elts)):
                continue
            if ast.unparse(xyz.elts[0]) not in (f"{x} + {width} / 2", f"{x} + {width} / 2.0"):
                continue
            for node, pair in zip(items,loop.iter.elts):
                if not isinstance(pair,(ast.Tuple,ast.List)) or len(pair.elts)!=2:
                    continue
                a,b = [variables.get(ast.unparse(v)) for v in pair.elts]
                if not a or not b or not math.isclose(b["default"],node["params"]["width"]):
                    continue
                if not math.isclose(a["default"]+b["default"]/2,node["params"]["bottom_face_center"][0]):
                    continue
                for var in (a,b):
                    if var["name"] not in refs:
                        refs[var["name"]] = var
                        expressions.append(var)
                start, span = [refs[var["name"]]["expr_id"] for var in (a,b)]
                key = node["node_id"]
                expressions.extend([dict(kind="const",value=2,expr_id=key+"_two"),
                                    dict(kind="expr",op="div",args=[span,key+"_two"],expr_id=key+"_half"),
                                    dict(kind="expr",op="add",args=[start,key+"_half"],expr_id=key+"_mid")])
                node["param_exprs"]=dict(width=dict(expr_id=span),bottom_face_center=[dict(expr_id=key+"_mid"),None,None])


def _scaled_spline_points(manifest):
    """Recover literal controls multiplied by a shared, source-verified length ratio."""
    candidates = {n["source"]["line"]:n for n in manifest.get("graph",{}).get("nodes",[])
                  if n["op"]=="add_bspline_rsketch" and n["params"].get("degree")==2
                  and "*" in (n.get("source") or {}).get("call_text","")}
    if not candidates or not manifest.get("source"):
        return
    source=Path(manifest["source"])
    if not source.is_file():
        return
    raw=source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=manifest.get("source_sha256"):
        return
    tree=ast.parse(raw)
    rows=manifest["expression_graph"]["nodes"]
    symbols={r["name"]:r for r in rows if r.get("kind")=="var"}
    variables={}
    for n in ast.walk(tree):
        if (isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
                and isinstance(n.value,ast.Call) and ast.unparse(n.value.func).endswith(".var")
                and n.value.args and isinstance(n.value.args[0],ast.Constant)):
            var=symbols.get(n.value.args[0].value)
            if var:
                variables[n.targets[0].id]=var
    for scope in (n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)):
        ratios={}
        for n in scope.body:
            if (isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
                    and isinstance(n.value,ast.BinOp) and isinstance(n.value.op,ast.Div)
                    and isinstance(n.value.left,ast.Name) and isinstance(n.value.right,ast.Constant)):
                var=variables.get(n.value.left.id)
                if var and var["default"]==n.value.right.value and var["default"]:
                    ratios[n.targets[0].id]=var
        for call in (n for n in ast.walk(scope) if isinstance(n,ast.Call) and n.lineno in candidates):
            points=next((k.value for k in call.keywords if k.arg=="control_points"),None)
            if not isinstance(points,(ast.List,ast.Tuple)) or len(points.elts)!=3:
                continue
            if not all(isinstance(p,(ast.List,ast.Tuple)) and len(p.elts)==2 for p in points.elts):
                continue
            coords=[c for p in points.elts for c in p.elts]
            if not all(isinstance(c,ast.BinOp) and isinstance(c.op,ast.Mult)
                       and isinstance(c.left,ast.Constant) and isinstance(c.right,ast.Name) for c in coords):
                continue
            scale=ratios.get(coords[0].right.id)
            node=candidates[call.lineno]
            recorded=node["params"]["control_points"]
            if (not scale or any(ratios.get(c.right.id)!=scale for c in coords)
                    or recorded!=[[p.elts[0].left.value,p.elts[1].left.value] for p in points.elts]):
                continue
            node["scaled_by"]=scale["expr_id"]


def _affine(node, names):
    """Evaluate only affine length expressions and short literal point lists."""
    if isinstance(node,ast.Name):
        return names[node.id]
    if isinstance(node,ast.Constant) and type(node.value) in (int,float):
        return float(node.value), {}
    if isinstance(node,(ast.List,ast.Tuple)):
        return [_affine(child,names) for child in node.elts]
    if isinstance(node,ast.Subscript):
        return _affine(node.value,names)[ast.literal_eval(node.slice)]
    if isinstance(node,ast.ListComp) and len(node.generators)==1:
        gen=node.generators[0]
        if gen.ifs or not isinstance(gen.target,ast.Tuple):
            raise ValueError("Not a literal coordinate list")
        keys=[v.id for v in gen.target.elts if isinstance(v,ast.Name)]
        return [_affine(node.elt,dict(names,**dict(zip(keys,row,strict=True))))
                for row in _affine(gen.iter,names)]
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub):
        value,weights=_affine(node.operand,names)
        return -value, {k:-a for k,a in weights.items()}
    if isinstance(node,ast.BinOp):
        x,a=_affine(node.left,names)
        y,b=_affine(node.right,names)
        if isinstance(node.op,(ast.Add,ast.Sub)):
            sign=1 if isinstance(node.op,ast.Add) else -1
            return x+sign*y, {k:a.get(k,0)+sign*b.get(k,0) for k in a.keys() | b.keys()}
        if isinstance(node.op,ast.Mult) and not (a and b):
            return x*y,{k:v*(y if a else x) for k,v in (a or b).items()}
        if isinstance(node.op,ast.Div) and not b and y:
            return x/y,{k:v/y for k,v in a.items()}
    raise ValueError("Not an affine expression")


def _spline_formulas(manifest):
    """Restore source bindings for numeric interior poles without executing source code."""
    curves={}
    for node in manifest.get("graph",{}).get("nodes",[]):
        if node["op"]!="add_bspline_rsketch" or node.get("scaled_by"):
            continue
        p=node["params"]
        if (p.get("start")==p.get("end") or not p.get("control_points")
                or any(isinstance(pt,dict) for pt in p["control_points"])):
            continue
        line=(node.get("source") or {}).get("line")
        if line:
            curves[line]=node if line not in curves else None
    if not curves or not manifest.get("source"):
        return
    source=Path(manifest["source"])
    if not source.is_file():
        return
    raw=source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=manifest.get("source_sha256"):
        return
    tree=ast.parse(raw)
    lengths={r["name"]:r for r in manifest["expression_graph"]["nodes"]
             if r.get("kind")=="var" and r.get("unit")=="mm"}
    variables={}
    for n in ast.walk(tree):
        if not isinstance(n,ast.Assign) or not isinstance(n.targets[0],ast.Name):
            continue
        call=n.value
        if not isinstance(call,ast.Call) or not ast.unparse(call.func).endswith(".var"):
            continue
        name=call.args[0] if call.args else next((k.value for k in call.keywords if k.arg=="name"),None)
        if isinstance(name,ast.Constant) and name.value in lengths:
            var=lengths[name.value]
            variables[n.targets[0].id]=(var["default"],{var["expr_id"]:1.0})
    for scope in (n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)):
        names={k.arg:variables[k.arg] for k in scope.args.args if k.arg in variables}
        for stmt in scope.body:
            if not isinstance(stmt,ast.Assign) or len(stmt.targets)!=1:
                continue
            target,expr=stmt.targets[0],stmt.value
            curve=curves.get(stmt.lineno)
            try:
                if curve and isinstance(expr,ast.Call):
                    poles=next((k.value for k in expr.keywords if k.arg=="control_points"),None)
                    resolved=_affine(poles,names)
                    coords=curve["params"]["control_points"]
                    if len(resolved)!=len(coords) or any(math.dist([x,y],pt)>1e-7
                            for ((x,_),(y,_)),pt in zip(resolved,coords)):
                        continue
                    weights=[[wx,wy] for (_,wx),(_,wy) in resolved]
                    if any(wx or wy for wx,wy in weights[1:-1]):
                        curve["pole_formulas"]=weights
                elif isinstance(target,ast.Name):
                    names[target.id]=_affine(expr,names)
                elif isinstance(target,ast.Subscript) and isinstance(target.value,ast.Name):
                    names[target.value.id][ast.literal_eval(target.slice)]=_affine(expr,names)
            except (KeyError,TypeError,ValueError,IndexError):
                if isinstance(target,ast.Name):
                    names.pop(target.id,None)
                elif isinstance(target,ast.Subscript) and isinstance(target.value,ast.Name):
                    names.pop(target.value.id,None)


def bind_rotations(manifest):
    _scaled_spline_points(manifest)
    _spline_formulas(manifest)
    _loop_bindings(manifest)
    rotations = recover_rotations(manifest)
    if not rotations:
        return
    variables = manifest["expression_graph"]["nodes"]
    for n in manifest["graph"]["nodes"]:
        if n["op"] != "make_sketch_rsketch":
            continue
        ref = rotations.get(n["params"]["sketch_id"])
        if ref:
            expr = next((row for row in variables if row.get("name")==ref["name"]),None)
            if not expr:
                variables.append(ref)
                expr=ref
            n.setdefault("param_exprs",{}).setdefault("plane",{})["xy_angle"] = {"expr_id":expr["expr_id"]}
