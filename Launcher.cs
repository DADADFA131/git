using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

public static class Launcher
{
    [STAThread]
    public static void Main()
    {
        string baseDir = AppDomain.CurrentDomain.BaseDirectory;
        string mainPath = Path.Combine(baseDir, "main.py");

        if (!File.Exists(mainPath))
        {
            MessageBox.Show("未找到 main.py，请将 exe 放在程序目录内运行。", "启动失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }

        string bundledPythonw = Path.Combine(baseDir, "python", "pythonw.exe");
        string bundledPython = Path.Combine(baseDir, "python", "python.exe");
        string[] commands = new string[]
        {
            bundledPythonw + "|\"" + mainPath + "\"",
            bundledPython + "|\"" + mainPath + "\""
        };

        foreach (string item in commands)
        {
            string[] parts = item.Split(new char[] {'|'}, 2);
            try
            {
                ProcessStartInfo info = new ProcessStartInfo();
                info.FileName = parts[0];
                info.Arguments = parts[1];
                info.WorkingDirectory = baseDir;
                info.UseShellExecute = false;
                Process.Start(info);
                return;
            }
            catch
            {
            }
        }

        MessageBox.Show("未找到内置 Python 运行时。请确认 exe 同目录存在 python 文件夹。", "启动失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
    }
}
