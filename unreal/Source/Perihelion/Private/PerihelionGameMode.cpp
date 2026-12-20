#include "PerihelionGameMode.h"
#include "PerihelionWorld.h"
#include "PerihelionCharacter.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "Engine/World.h"
APerihelionGameMode::APerihelionGameMode()
{
    DefaultPawnClass=APerihelionCharacter::StaticClass();
    PlayerControllerClass=APlayerController::StaticClass();
}
void APerihelionGameMode::InitGame(const FString& MapName,const FString& Options,FString& ErrorMessage)
{
    Super::InitGame(MapName,Options,ErrorMessage);
    if(!TActorIterator<APerihelionWorld>(GetWorld()))GetWorld()->SpawnActor<APerihelionWorld>();
}
