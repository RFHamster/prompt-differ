$projectDir = "C:\Workspace\prompt-differ"
$desktop    = [Environment]::GetFolderPath("Desktop")
$shortcut   = "$desktop\Prompt Differ.lnk"

$wsh  = New-Object -ComObject WScript.Shell
$link = $wsh.CreateShortcut($shortcut)

# Try Windows Terminal first, fall back to cmd
$wt = Get-Command wt.exe -ErrorAction SilentlyContinue
if ($wt) {
    $link.TargetPath  = "wt.exe"
    $link.Arguments   = "--title `"Prompt Differ`" cmd /c `"$projectDir\pdiff.bat`""
} else {
    $link.TargetPath  = "cmd.exe"
    $link.Arguments   = "/k `"$projectDir\pdiff.bat`""
}

$link.WorkingDirectory = $projectDir
$link.WindowStyle      = 1   # normal window
$link.Description      = "Prompt Differ - side-by-side diff viewer"
$link.IconLocation     = "$projectDir\icon.ico, 0"
$link.Save()

Write-Host "Shortcut created: $shortcut" -ForegroundColor Green
