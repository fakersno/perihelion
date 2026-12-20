#pragma once
#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "PerihelionGameMode.generated.h"

UCLASS()
class PERIHELION_API APerihelionGameMode : public AGameModeBase
{
    GENERATED_BODY()
public:
    APerihelionGameMode();
    virtual void InitGame(const FString& MapName,const FString& Options,FString& ErrorMessage) override;
};
