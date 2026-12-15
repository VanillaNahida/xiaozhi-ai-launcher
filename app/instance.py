"""One control window per Windows user, including while hidden in the tray."""

from PySide6.QtCore import QObject, QLockFile, QStandardPaths, Signal, QDir
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    activate = Signal()

    def __init__(self, name="VanillaNahida.XiaozhiDesktop"):
        super().__init__()
        directory = QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)
        QDir().mkpath(directory)
        self.name = name
        self.lock = QLockFile(directory + "/" + name + ".lock")
        self.lock.setStaleLockTime(0)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self._open)

    def acquire(self):
        if self.lock.tryLock(0):
            if not self.server.listen(self.name):
                self.lock.unlock()
                raise RuntimeError(self.server.errorString())
            return True
        if self.lock.error() != QLockFile.LockFailedError:
            raise RuntimeError("无法创建实例锁，请检查用户目录权限。")
        client = QLocalSocket()
        for _ in range(10):
            client.connectToServer(self.name)
            if client.waitForConnected(300):
                client.disconnectFromServer()
                return False
            client.abort()
            import time
            time.sleep(0.05)
        return False

    def _open(self):
        while self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            client.disconnectFromServer()
            client.deleteLater()
        self.activate.emit()
