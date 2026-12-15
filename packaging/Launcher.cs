// Portable Windows shortcut. The application itself still runs from Python sources.
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

class Launcher
{
    [STAThread]
    static int Main()
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        try
        {
            if (!File.Exists(Path.Combine(root, "Start.bat")) ||
                !File.Exists(Path.Combine(root, "runtime", "conda_env", "pythonw.exe")))
                throw new FileNotFoundException("请将启动器放在包含 Start.bat 和 runtime 的一键包根目录。");
            var info = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "cmd.exe"),
                                            "/d /c Start.bat --launcher");
            info.WorkingDirectory = root;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            using (Process child = Process.Start(info))
            {
                child.WaitForExit();
                if (child.ExitCode != 0)
                    throw new Exception("启动失败，请运行 Start.bat 查看详细信息。");
            }
            return 0;
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "小智 AI Desktop", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
