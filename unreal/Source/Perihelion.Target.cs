using UnrealBuildTool;
using System.Collections.Generic;

public class PerihelionTarget : TargetRules
{
    public PerihelionTarget(TargetInfo Target) : base(Target)
    {
        Type = TargetType.Game;
        DefaultBuildSettings = BuildSettingsVersion.V7;
        IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_8;
        ExtraModuleNames.Add("PerihelionShaders");
        ExtraModuleNames.Add("Perihelion");
    }
}
