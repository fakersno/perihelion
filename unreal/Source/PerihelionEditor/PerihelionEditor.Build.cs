using UnrealBuildTool;

public class PerihelionEditor : ModuleRules
{
    public PerihelionEditor(ReadOnlyTargetRules Target) : base(Target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
        PublicDependencyModuleNames.AddRange(new[] { "Core", "CoreUObject", "Engine", "Perihelion", "EnhancedInput", "InputCore" });
        PrivateDependencyModuleNames.AddRange(new[] {
            "UnrealEd", "MeshDescription", "StaticMeshDescription", "AssetRegistry", "PhysicsCore", "MaterialEditor"
        });
    }
}
