"""Program display names without changing the existing Qt settings namespace."""


def application_display_name(*, layout=False, standalone_panel=None):
    if layout:
        return "PyControls"
    return {"routes": "PyRoutes", "lcs": "PyLCS"}.get(standalone_panel, "PyCab")
