# Chep token cua server QC (Docker) vao clipboard, KHONG in ra man hinh.
# Sau do dan (Ctrl+V) vao o Token o trang Tuy chon cua extension. Chi can lam mot lan: token duoc giu giua cac lan chay.
param([string]$Container = "cuboid-qc-qc-server-1", [string]$File = "")
if ($File) { $t = (Get-Content -Raw $File).Trim() }
else { $t = (docker exec $Container cat /state/.qc_token) -join "" }
$t = $t.Trim()
if (-not $t) { Write-Error "Khong doc duoc token. Server Docker da chay chua? (docker compose up -d)"; exit 1 }
Set-Clipboard -Value $t
Write-Host ("Da chep token ({0} ky tu) vao clipboard. Mo Tuy chon extension, dan vao o Token, bam Luu." -f $t.Length)
