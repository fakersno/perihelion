# On each build run .\Tests\planet_profile.ps1 before -Five (then after -Five).
# Add -LockTime to both runs for matching screenshots instead of timing.
# Compare both maps with python Tests/planet_sweep.py before after.
param([Parameter(Mandatory)][string]$Run, [switch]$Legacy, [switch]$Sweep, [switch]$Five,
      [switch]$NoReadback, [switch]$Cpu, [string]$Weather='fronts', [switch]$LockTime, [switch]$Shuttle)
$ErrorActionPreference='Stop'
if($Five){
    if($Cpu -or $Shuttle -or ($PSBoundParameters.ContainsKey('Weather') -and $Weather -ne 'overcast')){
        throw '-Five requires the overcast GPU route and cannot be combined with -Cpu or -Shuttle.'
    }
    $Sweep=$true; $Weather='overcast'
    if(!$LockTime){$NoReadback=$true}
}
if($Shuttle){$Sweep=$true; $NoReadback=$true}
if($Sweep -and $Legacy){throw 'Use -Legacy with the original terrain comparison. -Sweep expects orbital terrain on both builds.'}
if($LockTime -and (!$Sweep -or $Cpu -or $NoReadback)){throw '-LockTime requires -Sweep with screenshots.'}
$qa="$PSScriptRoot/../Saved/PlanetQA"
$project=(Resolve-Path "$PSScriptRoot/../Perihelion.uproject").Path
$engine=if($env:UE_ENGINE){$env:UE_ENGINE}else{'E:/UnrealEngine'}
$editor="$engine/Engine/Binaries/Win64/UnrealEditor.exe"
$runDir=(New-Item -ItemType Directory -Path "$qa/$Run").FullName
$night='390|alabaster|-0.987649,-0.057058,-0.145924|140|at:-0.98354,-0.050544,-0.173478,133|102|0,0|0'
$shots=@(
 "warm|$night"
 "night|$night|csvprofile start"
 'orbit|0|alabaster|-0.62,0.55,0.22|9900|alabaster|54|0,0|0'
 'coast|300|alabaster|0.90793,-0.18083,0.38340|95|at:0.92171,-0.08727,0.38260,24|82|0,0|0'
 'term|0|alabaster|-1,0,0|4200|alabaster|88|0,0|0'
 'lullFar|0|alabaster|toward:lull|1000|lull|55|0,0|0'
 'lull|0|lull|toward:aubade:45|4500|lull|42|0,0|0|csvprofile stop'
 'dawn|0|dawnhollow|toward:aubade:25|13000|dawnhollow|50|0,0|0'
 'hush|0|hush|toward:aubade:45|4500|hush|42|0,0|0'
 'mercury|0|mercury|toward:aubade:45|12000|mercury|42|0,0|0'
 'cinnabar|0|cinnabar|toward:aubade:45|27000|cinnabar|42|0,0|0'
 'nacre|0|nacre|toward:aubade:45|30000|nacre|55|0,0|0'
 'return|300|alabaster|0.90793,-0.18083,0.38340|95|at:0.92171,-0.08727,0.38260,24|82|0,0|0'
)
if ($Sweep) {
    # Begin capture on the warm-up view so every measured cut has a CSV marker.
    $shots=@(
        "warm|$night|csvprofile start"
        "night|$night"
        'sea|0|alabaster|toward:aubade:90|50|aubade|100|0,0|0'
        'cloud|0|alabaster|toward:aubade:75|390|aubade|100|0,0|0'
        'shore|300|alabaster|0.90793,-0.18083,0.38340|95|at:0.92171,-0.08727,0.38260,24|82|0,0|0'
        'surf|300|alabaster|0.90793,-0.18083,0.38340|95|alabaster|85|0,0|0'
        $shots[2..5]
        ($shots[6] -replace '\|csvprofile stop$','')
        $shots[7..12]
        'end|300|alabaster|0.90793,-0.18083,0.38340|95|at:0.92171,-0.08727,0.38260,24|82|0,0|0|csvprofile stop'
    )
}
if($Shuttle){
    $route=$shots
    $shots=@($route[0])
    foreach($i in 1..10){
        $shots+=($route -match '^nacre\|' -replace '^nacre',"nacre$i")
        $shots+=($route -match '^return\|' -replace '^return',"return$i")
    }
    $shots+=$route[-1]
}
$routes=[ordered]@{System=$shots}
if($Five){
    $routes.System=@(
        $shots -match '^(warm|night|sea|cloud|shore|orbit|term|hush|mercury|cinnabar|nacre|return)\|'
        foreach($body in 'hush','mercury','cinnabar'){
            "${body}_near|0|$body|toward:aubade:45|50|$body|85|0,0|0"
        }
        $shots[-1]
    )
    $orbit='0|vesper|0.82982,0.37392,0.41423|11500|vesper|55|0,0|0'
    $routes.Vesper=@(
        "warm|$orbit|csvprofile start"
        "vesper|$orbit"
        'vterm|0|vesper|toward:aubade:90|4200|vesper|90|0,0|0'
        'vnear|0|vesper|0.80780389,0.37260789,0.45674527|50|vesper|85|0,0|0'
        'vbasin|0|vesper|0.80780389,0.37260789,0.45674527|12|at:0.92,0.36,0.12,65|82|0,0|0'
        "end|$orbit|csvprofile stop"
    )
}
foreach($map in $routes.Keys){
    $dir=if($Five){(New-Item -ItemType Directory -Path "$runDir/$map").FullName}else{$runDir}
    $routes[$map] | Set-Content "$dir/list.txt" -Encoding ascii
    $argv=@("`"$project`"","/Game/Perihelion/Maps/$map",'-game','-RenderOffscreen','-NoRayTracing','-csvGpuStats','-csvcategories=RHI,DrawCall','-windowed','-ForceRes','-ResX=1348','-ResY=1022','-NoSound','-nosplash','-unattended','-NoP4',"-PerihelionPhotoList=`"$dir/list.txt`"","-PerihelionShotDir=`"$dir`"","-PerihelionShotDelay=5","-PerihelionShotSettle=5","-Abslog=`"$dir/game.log`"")
    if($Legacy){$argv+='-PerihelionFullTerrain'}
    if($Sweep){
        $argv+="-PerihelionWeather=$Weather"
        $argv=$argv -replace 'ShotSettle=5','ShotSettle=3.5'
    }
    if($NoReadback -or $Cpu){$argv+='-PerihelionNoReadback'}
    if($Five){$argv+='-PerihelionKeepScatter'}
    if($map -eq 'Vesper'){$argv+='-ini:Game:[/Script/Perihelion.PerihelionSettings]:StartBody=vesper'}
    if($Shuttle){$argv=$argv -replace 'ShotSettle=3.5','ShotSettle=1'}
    if($LockTime){
        # For image regression only. Wall-clock performance comes from the unrestricted runs.
        $argv+=@('-Deterministic','-FPS=24')
    }
    if($Cpu){
        # Logic smoke test only. The short NullRHI capture has no GPU counters.
        $editor=$editor.Replace("UnrealEditor.exe","UnrealEditor-Cmd.exe")
        $argv=$argv -replace '-RenderOffscreen','-NullRHI' -replace 'ShotSettle=[.0-9]+','ShotSettle=1'
    }
    $p=Start-Process $editor -WindowStyle Hidden -ArgumentList $argv -PassThru
    $p.WaitForExit()
    if ($p.ExitCode -or !(Select-String -Path "$dir/game.log" -SimpleMatch 'list finished') -or (Select-String -Path "$dir/game.log" -Pattern 'Failed to compile Material|Fatal error:|LogTemp: Error:|Ensure condition failed')) {throw "See $dir/game.log"}
    $csv=(Select-String -Path "$dir/game.log" -Pattern 'Writing CSV to file : (.+\.csv)' | Select-Object -Last 1).Matches[0].Groups[1].Value
    Copy-Item -LiteralPath "$qa/../Profiling/CSV/$(Split-Path $csv -Leaf)" -Destination "$dir/profile.csv"
}
Write-Output "$Run OK"
