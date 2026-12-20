using UnrealBuildTool;
using System.Collections.Generic;

public class PerihelionEditorTarget : TargetRules
{
    public PerihelionEditorTarget(TargetInfo Target) : base(Target)
    {
        Type = TargetType.Editor;
        DefaultBuildSettings = BuildSettingsVersion.V7;
        IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_8;
        ExtraModuleNames.Add("PerihelionShaders");
        ExtraModuleNames.Add("Perihelion");
        ExtraModuleNames.Add("PerihelionEditor");
    }
}
