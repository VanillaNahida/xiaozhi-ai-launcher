$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
$root = Split-Path -Parent $PSScriptRoot
$icon = Join-Path $root "app\assets\xiaozhi-logo.ico"
$source = [Drawing.Image]::FromFile((Join-Path $root "app\assets\xiaozhi-logo.png"))
$sizes = 16,20,24,32,40,48,64,96,128,256
$writer = [IO.BinaryWriter]::new([IO.File]::Create($icon))
try {
    $writer.Write([uint16]0)
    $writer.Write([uint16]1)
    $writer.Write([uint16]$sizes.Count)
    $offset = 6 + 16 * $sizes.Count
    foreach ($size in $sizes) {
        $bitmap = [Drawing.Bitmap]::new($size, $size)
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        $buffer = [IO.MemoryStream]::new()
        try {
            $graphics.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $graphics.PixelOffsetMode = [Drawing.Drawing2D.PixelOffsetMode]::Half
            $graphics.DrawImage($source, 0, 0, $size, $size)
            $bitmap.Save($buffer, [Drawing.Imaging.ImageFormat]::Png)
            $writer.Write([byte]($size % 256))
            $writer.Write([byte]($size % 256))
            $writer.Write([uint16]0)
            $writer.Write([uint16]1)
            $writer.Write([uint16]32)
            $writer.Write([uint32]$buffer.Length)
            $writer.Write([uint32]$offset)
            $position = $writer.BaseStream.Position
            $writer.BaseStream.Position = $offset
            $writer.Write($buffer.ToArray())
            $offset += $buffer.Length
            $writer.BaseStream.Position = $position
        } finally {
            $graphics.Dispose()
            $bitmap.Dispose()
            $buffer.Dispose()
        }
    }
} finally {
    $writer.Dispose()
    $source.Dispose()
}
$compiler = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $compiler /nologo /target:winexe /codepage:65001 /reference:System.Windows.Forms.dll "/win32icon:$icon" "/out:$root\XiaozhiDesktop.exe" "$PSScriptRoot\Launcher.cs"
if ($LASTEXITCODE) { throw "Launcher build failed" }
