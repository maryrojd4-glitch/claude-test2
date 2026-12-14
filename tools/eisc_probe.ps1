Copy-Item w/eisc_con.exe game_data/
Copy-Item w/new.txt game_data/script.txt
Set-Location game_data
Add-Type -TypeDefinition @"
using System; using System.Text; using System.Runtime.InteropServices;
public class W { public delegate bool CB(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr p, CB cb, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Auto)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  public static string Texts(IntPtr h){ var sb=new StringBuilder(); EnumChildWindows(h,(c,l)=>{var t=new StringBuilder(2000);GetWindowText(c,t,2000);sb.AppendLine("["+t+"]");return true;},IntPtr.Zero); return sb.ToString(); } }
"@
$p = Start-Process -FilePath .\eisc_con.exe -PassThru -WindowStyle Hidden
Start-Sleep -Seconds 12
$p.Refresh()
Write-Host "HasExited=$($p.HasExited) Title=[$($p.MainWindowTitle)]"
Write-Host ("DIALOG TEXTS: " + [W]::Texts($p.MainWindowHandle))
if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force }
