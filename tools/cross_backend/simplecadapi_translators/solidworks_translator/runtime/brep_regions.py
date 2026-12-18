"""Import only the recorded region, leaving downstream operations on the graph."""


def _import_brep_region(runtime, node):
    import base64
    import tempfile
    import zlib
    from pathlib import Path

    is_shell = node['op'] == 'load_brep_region_rshell'
    node_id = node['node_id']
    main_title = str(_maybe_call(runtime.model.GetTitle))
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / ('region_' + Path(folder).name + '.step')
        path.write_bytes(zlib.decompress(base64.b64decode(node['params']['_region_step'])))
        # LoadFile4's final parameter is an [in, out] error code under makepy.
        import_data = runtime.sw.GetImportFileData(str(path))
        document, errors = runtime.sw.LoadFile4(str(path), 'r', import_data, 0)
        if document is None:
            raise RuntimeError(f'SolidWorks could not import the BREP region, errors={errors}')
        try:
            part = _solidworks_interface(document, 'IPartDoc', runtime.actual_type_library)
            bodies = list(part.GetBodies2(1 if is_shell else SW_SOLID_BODY, False) or ())
            if len(bodies) != 1:
                raise RuntimeError(f'Expected one region body of the requested type, got {len(bodies)}')
            temporary = _maybe_call(bodies[0].Copy)
        finally:
            runtime.sw.CloseDoc(str(_maybe_call(document.GetTitle)))
            runtime._activate_document(main_title)

    if MODEL_SCALE != 1.0:
        scale = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, MODEL_SCALE, 0, 0, 0]
        temporary = runtime._apply_transform_to_temp_body(temporary, scale)
    if is_shell:
        sheet = runtime._insert_surface_body(temporary, node_id, 'Imported BREP shell has no feature history')
        return {'kind': 'surface_body', 'body': sheet, 'region': True}
    body = runtime._create_feature_from_body(temporary, f'SimpleCAD_{node_id}_region')
    return {'kind': 'body', 'body': body}
