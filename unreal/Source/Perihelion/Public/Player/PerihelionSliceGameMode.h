#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "PerihelionSliceGameMode.generated.h"

/** Game mode for the authored solar-system map: spawns the Dayling; the frame subsystem does the rest. */
UCLASS()
class PERIHELION_API APerihelionSliceGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	APerihelionSliceGameMode();
};
