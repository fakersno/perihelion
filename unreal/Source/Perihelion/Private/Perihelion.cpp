#include "Modules/ModuleManager.h"

#if WITH_DEV_AUTOMATION_TESTS
void StartPerihelionRuntimeSmoke();
#endif

class FPerihelionModule : public FDefaultGameModuleImpl
{
public:
    virtual void StartupModule() override
    {
        FDefaultGameModuleImpl::StartupModule();
#if WITH_DEV_AUTOMATION_TESTS
        StartPerihelionRuntimeSmoke();
#endif
    }
};
IMPLEMENT_PRIMARY_GAME_MODULE(FPerihelionModule, Perihelion, "Perihelion");
