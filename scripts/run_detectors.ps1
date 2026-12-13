# Chay 3 detector 3D (OpenPCDet) trong Docker (GPU) tren cac canh pilot -> data/detections/<scene>/<model>.json,
# roi do tim box thieu: python -m cuboidqc.evaluation.missing_eval
# Lan dau: docker build -t cuboid-qc-detector docker/detector   (va them -Download de tai weight vao data/detector_ckpt)
#   .\scripts\run_detectors.ps1 -Download
#   .\scripts\run_detectors.ps1 -Models centerpoint -Scenes scene-0103
param(
    [string]$NuScenes = "V:\data\nuscenes",
    [string[]]$Models = @(),
    [string[]]$Scenes = @(),
    [switch]$Download,
    [string]$Image = "cuboid-qc-detector"
)
$repo = Split-Path -Parent $PSScriptRoot
$cmd = @("python", "-m", "cuboidqc.evaluation.run_detector", "--dataroot", "/nusc")
if ($Download) { $cmd += "--download" }
if ($Models.Count) { $cmd += "--models"; $cmd += $Models }
if ($Scenes.Count) { $cmd += "--scenes"; $cmd += $Scenes }
# nuScenes chi doc (:ro); repo mount de ghi ket qua vao data/
docker run --rm --gpus all --shm-size 2g -v "${repo}:/work" -v "${NuScenes}:/nusc:ro" $Image @cmd
if ($LASTEXITCODE -ne 0) { Write-Error "Detector loi (ma $LASTEXITCODE)"; exit $LASTEXITCODE }
