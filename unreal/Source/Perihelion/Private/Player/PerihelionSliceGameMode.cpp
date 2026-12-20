#include "Player/PerihelionSliceGameMode.h"

#include "Player/PerihelionPlayer.h"

APerihelionSliceGameMode::APerihelionSliceGameMode()
{
	DefaultPawnClass = APerihelionPlayer::StaticClass();
}
