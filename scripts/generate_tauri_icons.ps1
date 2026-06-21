param(
    [int[]]$Sizes = @(32, 128, 256)
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$IconDir = Join-Path $Root "web\src-tauri\icons"
$TauriDist = Join-Path $Root "web\tauri-dist"
$PublicDir = Join-Path $Root "web\public"
$SourceSvg = Join-Path $Root "assets\pacmed-pacmac.svg"

New-Item -ItemType Directory -Path $IconDir -Force | Out-Null
New-Item -ItemType Directory -Path $TauriDist -Force | Out-Null
New-Item -ItemType Directory -Path $PublicDir -Force | Out-Null

Copy-Item -LiteralPath $SourceSvg -Destination (Join-Path $TauriDist "icon.svg") -Force
Copy-Item -LiteralPath $SourceSvg -Destination (Join-Path $PublicDir "pacmed-icon.svg") -Force

Add-Type -AssemblyName System.Drawing

function New-RoundedRectanglePath {
    param(
        [float]$X,
        [float]$Y,
        [float]$Width,
        [float]$Height,
        [float]$Radius
    )

    $Path = [System.Drawing.Drawing2D.GraphicsPath]::new()
    $Diameter = $Radius * 2
    $Path.AddArc($X, $Y, $Diameter, $Diameter, 180, 90)
    $Path.AddArc($X + $Width - $Diameter, $Y, $Diameter, $Diameter, 270, 90)
    $Path.AddArc($X + $Width - $Diameter, $Y + $Height - $Diameter, $Diameter, $Diameter, 0, 90)
    $Path.AddArc($X, $Y + $Height - $Diameter, $Diameter, $Diameter, 90, 90)
    $Path.CloseFigure()
    return $Path
}

function New-PacMedBitmap {
    param([int]$Size)

    $Bitmap = [System.Drawing.Bitmap]::new($Size, $Size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $Graphics = [System.Drawing.Graphics]::FromImage($Bitmap)
    $Graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $Graphics.Clear([System.Drawing.Color]::Transparent)

    $Scale = $Size / 512.0
    function S([double]$Value) { return [single]($Value * $Scale) }

    $BgPath = New-RoundedRectanglePath -X 0 -Y 0 -Width $Size -Height $Size -Radius (S 104)
    $BgBrush = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
        [System.Drawing.PointF]::new((S 88), (S 48)),
        [System.Drawing.PointF]::new((S 424), (S 464)),
        [System.Drawing.ColorTranslator]::FromHtml("#14b8a6"),
        [System.Drawing.ColorTranslator]::FromHtml("#0f172a")
    )
    $Graphics.FillPath($BgBrush, $BgPath)

    $BottomShadow = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(52, 2, 6, 23))
    $PlateShadow = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(76, 2, 6, 23))
    $CrossShadow = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(96, 7, 89, 133))
    $White = [System.Drawing.SolidBrush]::new([System.Drawing.ColorTranslator]::FromHtml("#ffffff"))
    $WhiteSoft = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(78, 236, 254, 255))
    $WhiteGlow = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(88, 255, 255, 255))
    $HighlightPen = [System.Drawing.Pen]::new([System.Drawing.Color]::FromArgb(82, 236, 254, 255), (S 16))
    $HighlightPen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
    $HighlightPen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round

    $Graphics.FillEllipse($BottomShadow, (S 104), (S 386), (S 304), (S 72))

    $PlateShadowPath = New-RoundedRectanglePath -X (S 98) -Y (S 90) -Width (S 340) -Height (S 340) -Radius (S 88)
    $Graphics.FillPath($PlateShadow, $PlateShadowPath)

    $PlatePath = New-RoundedRectanglePath -X (S 86) -Y (S 72) -Width (S 340) -Height (S 340) -Radius (S 88)
    $PlateBrush = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
        [System.Drawing.PointF]::new((S 126), (S 86)),
        [System.Drawing.PointF]::new((S 386), (S 412)),
        [System.Drawing.ColorTranslator]::FromHtml("#34d399"),
        [System.Drawing.ColorTranslator]::FromHtml("#0e7490")
    )
    $Graphics.FillPath($PlateBrush, $PlatePath)

    $Graphics.DrawBezier($HighlightPen, (S 104), (S 84), (S 138), (S 56), (S 184), (S 40), (S 236), (S 36))
    $Graphics.FillEllipse($WhiteSoft, (S 116), (S 92), (S 246), (S 74))

    $CrossShadowV = New-RoundedRectanglePath -X (S 233) -Y (S 150) -Width (S 78) -Height (S 248) -Radius (S 20)
    $CrossShadowH = New-RoundedRectanglePath -X (S 148) -Y (S 235) -Width (S 248) -Height (S 78) -Radius (S 20)
    $Graphics.FillPath($CrossShadow, $CrossShadowV)
    $Graphics.FillPath($CrossShadow, $CrossShadowH)

    $CrossV = New-RoundedRectanglePath -X (S 217) -Y (S 132) -Width (S 78) -Height (S 248) -Radius (S 20)
    $CrossH = New-RoundedRectanglePath -X (S 132) -Y (S 217) -Width (S 248) -Height (S 78) -Radius (S 20)
    $CrossBrush = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
        [System.Drawing.PointF]::new((S 166), (S 144)),
        [System.Drawing.PointF]::new((S 346), (S 366)),
        [System.Drawing.ColorTranslator]::FromHtml("#ffffff"),
        [System.Drawing.ColorTranslator]::FromHtml("#dbeafe")
    )
    $Graphics.FillPath($CrossBrush, $CrossV)
    $Graphics.FillPath($CrossBrush, $CrossH)
    $Graphics.FillRectangle($WhiteGlow, (S 238), (S 150), (S 36), (S 212))
    $Graphics.FillRectangle($WhiteGlow, (S 150), (S 238), (S 212), (S 24))

    $BgPath.Dispose()
    $BgBrush.Dispose()
    $BottomShadow.Dispose()
    $PlateShadow.Dispose()
    $CrossShadow.Dispose()
    $White.Dispose()
    $WhiteSoft.Dispose()
    $WhiteGlow.Dispose()
    $HighlightPen.Dispose()
    $PlateShadowPath.Dispose()
    $PlatePath.Dispose()
    $PlateBrush.Dispose()
    $CrossShadowV.Dispose()
    $CrossShadowH.Dispose()
    $CrossV.Dispose()
    $CrossH.Dispose()
    $CrossBrush.Dispose()
    $Graphics.Dispose()
    return $Bitmap
}

$PngEntries = @()
foreach ($Size in $Sizes) {
    $Bitmap = New-PacMedBitmap -Size $Size
    $Name = if ($Size -eq 256) { "128x128@2x.png" } else { "$($Size)x$($Size).png" }
    $Path = Join-Path $IconDir $Name
    $Bitmap.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
    $Bitmap.Dispose()
    $PngEntries += [pscustomobject]@{ Size = $Size; Path = $Path }
}

if (-not ($PngEntries | Where-Object { $_.Size -eq 32 })) {
    throw "Se requiere un PNG 32x32 para el ICO."
}

$IcoPath = Join-Path $IconDir "icon.ico"
$IcoEntries = $PngEntries | Sort-Object Size
$Offset = 6 + ($IcoEntries.Count * 16)
$Buffers = @()

foreach ($Entry in $IcoEntries) {
    $Bytes = [System.IO.File]::ReadAllBytes($Entry.Path)
    $Buffers += [pscustomobject]@{
        Size = $Entry.Size
        Bytes = $Bytes
        Offset = $Offset
    }
    $Offset += $Bytes.Length
}

$Stream = [System.IO.File]::Create($IcoPath)
$Writer = [System.IO.BinaryWriter]::new($Stream)
try {
    $Writer.Write([uint16]0)
    $Writer.Write([uint16]1)
    $Writer.Write([uint16]$Buffers.Count)

    foreach ($Buffer in $Buffers) {
        $Dimension = if ($Buffer.Size -ge 256) { 0 } else { $Buffer.Size }
        $Writer.Write([byte]$Dimension)
        $Writer.Write([byte]$Dimension)
        $Writer.Write([byte]0)
        $Writer.Write([byte]0)
        $Writer.Write([uint16]1)
        $Writer.Write([uint16]32)
        $Writer.Write([uint32]$Buffer.Bytes.Length)
        $Writer.Write([uint32]$Buffer.Offset)
    }

    foreach ($Buffer in $Buffers) {
        $Writer.Write($Buffer.Bytes)
    }
} finally {
    $Writer.Dispose()
    $Stream.Dispose()
}

Copy-Item -LiteralPath $IcoPath -Destination (Join-Path $Root "assets\pacmed.ico") -Force
Write-Host "Iconos PacMed/Tauri generados en $IconDir"
