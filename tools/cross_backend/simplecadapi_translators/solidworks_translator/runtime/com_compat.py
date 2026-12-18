"""Bind pywin32 wrappers to the running application's actual type library."""


def _solidworks_wrapper_class(module, clsid):
    candidate = getattr(module, 'CLSIDToClassMap', {}).get(clsid)
    if candidate is not None:
        return candidate
    # Demand-generated child modules register individual classes and do not
    # expose the root module's CLSIDToClassMap.
    for candidate in vars(module).values():
        if isinstance(candidate, type) and str(getattr(candidate, 'CLSID', '')) == clsid:
            return candidate
    return None


def _bind_solidworks_dispatch(sw, version):
    from win32com.client import CLSIDToClass, gencache

    expected = SOLIDWORKS_API_MAJOR_BY_VERSION[normalize_solidworks_version(version)]
    type_library_source = 'application'
    try:
        type_info = sw._oleobj_.GetTypeInfo()
        type_library, _ = type_info.GetContainingTypeLib()
        dispatch_clsid = str(type_info.GetTypeAttr()[0])
    except (AttributeError, pythoncom.com_error):
        # Some SolidWorks automation proxies expose no type information.
        # Startup has already verified RevisionNumber; resolve that release's
        # registered library explicitly instead of accepting another year.
        type_library = pythoncom.LoadRegTypeLib(
            pythoncom.MakeIID('{83A33D31-27C5-11CE-BFD4-00400513BB57}'), expected, 0, 0
        )
        dispatch_clsid = '{83A33D22-27C5-11CE-BFD4-00400513BB57}'
        type_library_source = 'registered'
    attributes = type_library.GetLibAttr()
    library_id, lcid, major, minor = (
        attributes[0], attributes[1], attributes[3], attributes[4]
    )
    if major != expected:
        raise RuntimeError(
            'SolidWorks %s exposes unexpected type library major %s (expected %s)'
            % (version, major, expected)
        )
    module = gencache.EnsureModule(library_id, lcid, major, minor, bForDemand=True)
    if module is None:
        raise RuntimeError('Could not load the SolidWorks %s COM type library' % version)

    # Both releases share interface GUIDs. DispatchEx isolates the application,
    # but pywin32 can still select an already-loaded wrapper for the other year.
    # Rebind only this library's entries in this process; retain other libraries
    # and do not delete or reset the user's generated-wrapper cache.
    gencache.AddModuleToCache(library_id, lcid, major, minor, bFlushNow=False)
    CLSIDToClass.RegisterCLSIDsFromDict(module.CLSIDToClassMap)
    for clsid in module.CLSIDToPackageMap:
        if not CLSIDToClass.HasClass(clsid):
            continue
        existing = CLSIDToClass.GetClass(clsid)
        if existing.__module__.startswith(module.__name__ + '.'):
            continue
        actual_module = gencache.GetModuleForCLSID(clsid)
        if actual_module is not None:
            actual_class = _solidworks_wrapper_class(actual_module, clsid)
            if actual_class is not None:
                CLSIDToClass.RegisterCLSID(clsid, actual_class)

    actual_module = gencache.GetModuleForCLSID(dispatch_clsid)
    if actual_module is not None:
        actual_class = _solidworks_wrapper_class(actual_module, dispatch_clsid)
        if actual_class is not None:
            CLSIDToClass.RegisterCLSID(dispatch_clsid, actual_class)
    if not CLSIDToClass.HasClass(dispatch_clsid):
        raise RuntimeError('Could not bind the SolidWorks %s application COM interface' % version)
    wrapper = CLSIDToClass.GetClass(dispatch_clsid)
    if not (
        wrapper.__module__ == module.__name__
        or wrapper.__module__.startswith(module.__name__ + '.')
    ):
        raise RuntimeError('The SolidWorks application COM wrapper belongs to another version')
    return wrapper(sw._oleobj_), {
        'guid': str(library_id), 'lcid': lcid, 'major': major, 'minor': minor,
        'source': type_library_source,
    }


def _solidworks_interface(value, name, library):
    from win32com.client import gencache

    module = gencache.EnsureModule(
        library['guid'], library['lcid'], library['major'], library['minor'], bForDemand=True,
    )
    clsid = module.NamesToIIDMap[name]
    generated = gencache.GetModuleForCLSID(clsid)
    if generated is None or not (generated.__name__ == module.__name__
                                 or generated.__name__.startswith(module.__name__ + '.')):
        raise RuntimeError(f'SolidWorks could not bind {name} to the requested COM library')
    return getattr(generated, name)(getattr(value, '_oleobj_', value))


def _start_private_solidworks(progid, *, visible):
    """Start another SolidWorks process and bind only that process's ROT entry."""
    import re
    import subprocess
    import winreg

    clsid = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, progid + '\\CLSID')
    command = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, 'CLSID\\' + clsid + '\\LocalServer32')
    match = re.match(r'^\s*"?(.+?\.exe)(?:"|\s|$)', command, flags=re.IGNORECASE)
    if not match:
        raise RuntimeError(f'Invalid LocalServer32 command for {progid}')
    startup = subprocess.STARTUPINFO()
    if not visible:
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
    process = subprocess.Popen([os.path.expandvars(match[1])], startupinfo=startup)
    print('SIMPLECAD_SW_START=' + json.dumps({'pid': process.pid, 'progid': progid}), flush=True)
    name = f'SolidWorks_PID_{process.pid}'.casefold()
    try:
        context = pythoncom.CreateBindCtx(0)
        table = context.GetRunningObjectTable()
        expires = time.monotonic() + 60
        while time.monotonic() < expires and process.poll() is None:
            for moniker in table.EnumRunning():
                try:
                    entry = moniker.GetDisplayName(context, None)
                except pythoncom.com_error:
                    continue
                if entry.casefold() == name:
                    dispatch = table.GetObject(moniker).QueryInterface(pythoncom.IID_IDispatch)
                    app = win32com.client.Dispatch(dispatch)
                    if int(_maybe_call(app.GetProcessID)) != process.pid:
                        raise RuntimeError('SolidWorks ROT entry belongs to a different process')
                    return app
            time.sleep(0.25)
        code = process.poll()
        detail = f'; process exit code 0x{code & 0xffffffff:08x}' if code is not None else ''
        raise RuntimeError(f'SolidWorks process {process.pid} did not register its automation object{detail}')
    except BaseException:
        if process.poll() is None:
            process.terminate()
        raise
