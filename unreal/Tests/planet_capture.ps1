param(
    [Parameter(Mandatory)][string]$Run,
    [string]$Editor = 'E:/UnrealEngine/Engine/Binaries/Win64/UnrealEditor.exe',
    [string[]]$Maps = @('System','Vesper','SolarSystem'),
    [switch]$Lighting
)
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path "$PSScriptRoot/../Perihelion.uproject").Path
$shots = @{
    Alabaster = @(
        'lace|0|alabaster|-0.62,0.55,0.22|9900|alabaster|54|0,0|0'
        'lagoon|0|alabaster|-0.62,0.55,0.22|2250|alabaster|68|0,0|0'
        'scar|300|alabaster|0.90506,0.09874,0.41368|68|at:0.92036,0.01676,0.39259,44|86|0,0|0'
        'mouth|300|alabaster|0.90793,-0.18083,0.38340|95|at:0.92171,-0.08727,0.38260,24|82|0,0|0'
        'delta|300|alabaster|0.91910,-0.13505,0.37659|650|alabaster|75|0,0|0'
        'bars|300|alabaster|0.91910,-0.13505,0.37659|12|at:0.92171,-0.08727,0.38260,12|84|0,0|0'
        'night|0|alabaster|-1,0,0|4200|alabaster|88|0,0|0'
    )
    System = @(
        'alabaster_term|0|alabaster|-1,0,0|4200|alabaster|88|0,0|0'
        'alabaster_reef|0|alabaster|-0.62,0.55,0.22|11000|alabaster|55|0,0|0'
        'dawn_term|0|dawnhollow|toward:aubade:90|4200|dawnhollow|90|0,0|0'
        'dawn_day|0|dawnhollow|toward:aubade:25|13000|dawnhollow|50|0,0|0'
        'hush|0|hush|toward:aubade:45|4500|hush|42|0,0|0'
        'lull|0|lull|toward:aubade:45|4000|lull|42|0,0|0'
        'mercury|0|mercury|toward:aubade:45|12000|mercury|42|0,0|0'
        'cinnabar|0|cinnabar|toward:aubade:45|27000|cinnabar|42|0,0|0'
        'nacre|0|nacre|toward:aubade:45|30000|nacre|55|0,0|0'
    )
    Vesper = @(
        'vesper_day|0|vesper|0.82982,0.37392,0.41423|11500|vesper|55|0,0|0'
        'vesper_term|0|vesper|toward:aubade:90|4200|vesper|90|0,0|0'
        'vigil|0|vigil|toward:aubade:45|5000|vigil|45|0,0|0'
    )
    SolarSystem = @(
        'earth|180|earth|toward:sun:30|19000|earth|60|0,0|0'
        'coast|180|earth|-0.04989264,-0.95574855,-0.28992315|9|at:0.01,-0.956,-0.33,18|80|0,0|0'
        'earth_term|180|earth|toward:sun:90|4500|earth|98|0,0|0'
    )
}
if ($Lighting) {
    # Keep the normal cloud deck. A clear-sky nadir shot misses the whiteout in low flight.
    $Maps = @('Alabaster')
    $shots.Alabaster = @(
        'line|0|alabaster|toward:aubade:104|810|aubade|95|-75,-28|0'
        'line2|0|alabaster|toward:aubade:108|880|aubade|95|-70,-20|0'
        'water|0|alabaster|toward:aubade:104|500|alabaster|90|0,0|0'
        'glare|0|alabaster|toward:aubade:119|690|aubade|100|45,0|0'
        'low|0|alabaster|toward:aubade:112|280|aubade|100|55,0|0'
        'dark|0|alabaster|toward:aubade:123|690|aubade|100|70,0|0'
        'dusk|0|alabaster|toward:aubade:112|280|aubade|100|0,0|0'
        'noon|0|alabaster|toward:aubade:38|680|alabaster|90|0,0|0'
        'night|0|alabaster|toward:aubade:165|240|alabaster|90|0,0|0'
        'orbit|0|alabaster|toward:aubade:90|4900|alabaster|86|0,0|0'
        # Heights are above the seabed. The last view skims the water.
        'approach|0|alabaster|toward:aubade:104|225|aubade|100|35,0|0'
        'descent|0|alabaster|toward:aubade:104|185|aubade|100|35,0|0'
        'skim|0|alabaster|toward:aubade:104|150|aubade|100|35,0|0'
        # Same sea-level horizon from midnight through sunrise. The seabed is at -134 m.
        foreach ($second in 360,390,450,540,600,690,780) {
            "n$second|$second|alabaster|-0.987649,-0.057058,-0.145924|140|at:-0.98354,-0.050544,-0.173478,133|102|0,0|0"
        }
    )
}
foreach ($map in $Maps) {
    if (!$shots.ContainsKey($map)) { throw "Unknown map $map" }
    $dir = (New-Item -ItemType Directory -Path "$PSScriptRoot/../Saved/PlanetQA/$Run/$map").FullName
    $shots[$map] | Set-Content "$dir/list.txt" -Encoding ascii
    $arguments = @(
        "`"$project`"", "/Game/Perihelion/Maps/$map", '-game', '-RenderOffscreen', '-NoRayTracing',
        '-windowed', '-ResX=800', '-ResY=660', '-NoSound', '-nosplash', '-unattended', '-NoP4',
        "-PerihelionPhotoList=`"$dir/list.txt`"", "-PerihelionShotDir=`"$dir`"",
        '-PerihelionShotDelay=3', '-PerihelionShotSettle=2', "-Abslog=`"$dir/game.log`""
    )
    if ($map -eq 'Alabaster' -and !$Lighting) { $arguments += '-PerihelionWeather=clear' }
    $proc = Start-Process $Editor -WindowStyle Hidden -ArgumentList $arguments -PassThru
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0 -or !(Select-String -Path "$dir/game.log" -SimpleMatch 'list finished') -or
        (Select-String -Path "$dir/game.log" -Pattern 'Failed to compile Material|Fatal error:|LogTemp: Error:')) {
        throw "Check $dir/game.log"
    }
    foreach ($shot in $shots[$map]) {
        if (!(Test-Path "$dir/$($shot.Split('|')[0]).png")) { throw "Missing $shot" }
    }
    Write-Output "$map OK"
}
