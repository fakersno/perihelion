#pragma once

#include "CoreMinimal.h"
#include "ProceduralMeshComponent.h"
#include "PerihelionGroundPatch.generated.h"

/**
 * Solid ground under the player on a world too large to give collision everywhere. A planet's
 * terrain is drawn from hundreds of render-only meshes; this is one small invisible sheet of the
 * same ground (FPerihelionTerrain::SurfacePointCm, so with the micro relief the material adds),
 * rebuilt around the player whenever they near its edge. Used by bodies whose definition has
 * terrain but no baked collision chunks.
 */
UCLASS()
class PERIHELION_API UPerihelionGroundPatchComponent : public UProceduralMeshComponent
{
	GENERATED_BODY()

public:
	UPerihelionGroundPatchComponent(const FObjectInitializer& ObjectInitializer);

	static constexpr double ActivationDistanceCm = 30000.0;
	/** Side of the sheet, in metres, and the spacing of its points. */
	UPROPERTY(EditAnywhere, Category = "Perihelion") float SizeM = 96.f;
	UPROPERTY(EditAnywhere, Category = "Perihelion") float SpacingM = 1.5f;

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;
	/** Has the sheet rebuilt at the next tick (after the ground itself has changed). */
	void Forget() { Centre = FVector::ZeroVector; }
	/** True while there is solid ground under the player. */
	bool IsBuilt() const { return !Centre.IsZero(); }
	double SafeTravelPerTickCm() const { return SizeM * 10.0; }

private:
	void BuildAround(const class UPerihelionBodyDefinition& Definition, const FVector& LocalDirection);

	/** Planet-local direction the sheet is centred on; zero while there is none. */
	FVector Centre = FVector::ZeroVector;
};
