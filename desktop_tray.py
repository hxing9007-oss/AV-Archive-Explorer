"""WinForms tray icon for PyWebView."""
import logging


LOG=logging.getLogger(__name__)


class DesktopTray:
    def __init__(self,window,icon_path):
        self.window=window
        self.icon_path=str(icon_path)
        self.ready=False
        self.exiting=False
        self.tray=self.icon=self.menu=None

    def dispatch(self,operation):
        from System import Action
        native=self.window.native
        if native.InvokeRequired:
            native.BeginInvoke(Action(operation))
        else:
            operation()

    def attach(self,*_):
        if self.ready or self.exiting:return

        def install():
            from System.Drawing import Icon
            from System.Windows.Forms import ContextMenuStrip,MouseButtons,NotifyIcon
            self.icon=Icon(self.icon_path)
            self.menu=ContextMenuStrip()
            self.menu.Items.Add('打开主界面').Click+=lambda *_:self.show()
            self.menu.Items.Add('退出程序').Click+=lambda *_:self.exit()
            self.tray=NotifyIcon()
            self.tray.Text='映藏'
            self.tray.Icon=self.icon
            self.tray.ContextMenuStrip=self.menu
            self.tray.MouseClick+=lambda _,event:self.show() if event.Button==MouseButtons.Left else None
            self.tray.Visible=True
            self.ready=True

        def initialize():
            try:install()
            except Exception:LOG.exception('无法创建映藏系统托盘')

        self.dispatch(initialize)

    def hide(self):
        self.dispatch(self.window.native.Hide)

    def show(self):
        if self.exiting:return
        def reveal():
            from System.Windows.Forms import FormWindowState
            native=self.window.native
            native.Show()
            if native.WindowState==FormWindowState.Minimized:native.WindowState=FormWindowState.Normal
            native.Activate()
        self.dispatch(reveal)

    def dispose(self):
        self.ready=False
        if self.tray:
            self.tray.Visible=False
            self.tray.Dispose()
            self.tray=None
        if self.menu:self.menu.Dispose();self.menu=None
        if self.icon:self.icon.Dispose();self.icon=None

    def exit(self):
        if self.exiting:return
        self.exiting=True
        self.dispose()
        self.window.native.Close()
