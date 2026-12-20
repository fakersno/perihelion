#include "Misc/Paths.h"
#include "Modules/ModuleManager.h"
#include "ShaderCore.h"

class FPerihelionShadersModule : public IModuleInterface
{
public:
	virtual void StartupModule() override
	{
		// Shaders/ beside the project file, as /PerihelionShaders. A cooked game has its shaders compiled
		// already and need not have the folder.
		const FString Folder = FPaths::ConvertRelativePathToFull(FPaths::Combine(FPaths::ProjectDir(), TEXT("Shaders")));
		if (FPaths::DirectoryExists(Folder))
		{
			AddShaderSourceDirectoryMapping(TEXT("/PerihelionShaders"), Folder);
		}
	}
};

IMPLEMENT_MODULE(FPerihelionShadersModule, PerihelionShaders);
