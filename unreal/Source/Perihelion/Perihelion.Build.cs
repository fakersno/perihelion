using UnrealBuildTool;

public class Perihelion : ModuleRules
{
    public Perihelion(ReadOnlyTargetRules Target) : base(Target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
        PublicDependencyModuleNames.AddRange(new[] {
            "Core", "CoreUObject", "Engine", "InputCore", "EnhancedInput",
            "UMG", "Slate", "SlateCore", "Json", "JsonUtilities", "Niagara", "ProceduralMeshComponent", "DeveloperSettings", "RenderCore", "RHI", "PerihelionShaders"
        });
    }
}
