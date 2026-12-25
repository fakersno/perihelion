#include "Frame/PerihelionBody.h"

#include "Components/InstancedStaticMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "ProfilingDebugging/CsvProfiler.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Materials/MaterialParameterCollection.h"
#include "Kismet/KismetMaterialLibrary.h"
#include "Frame/PerihelionBodyDefinition.h"
#include "Frame/PerihelionFrameSubsystem.h"
#include "Frame/PerihelionGroundCover.h"
#include "Frame/PerihelionGroundPatch.h"
#include "Frame/PerihelionGroundSurface.h"
#include "Frame/PerihelionSeaSurface.h"
#include "Engine/CollisionProfile.h"
#include "SimulationMath.h"

namespace
{
	const FName GeneratedTag(TEXT("PerihelionGenerated"));

	template <typename T>
	T* AddGenerated(AActor* Owner, USceneComponent* Parent, const FName Name)
	{
		T* Component = NewObject<T>(Owner, MakeUniqueObjectName(Owner, T::StaticClass(), Name));
		Component->CreationMethod = EComponentCreationMethod::UserConstructionScript;
		Component->ComponentTags.Add(GeneratedTag);
		Component->SetMobility(EComponentMobility::Movable);
		Component->SetupAttachment(Parent);
		Component->RegisterComponent();
		return Component;
	}
}

APerihelionBody::APerihelionBody()
{
	PrimaryActorTick.bCanEverTick = false;
	Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	Root->SetMobility(EComponentMobility::Movable);
	SetRootComponent(Root);
	GroundCover = CreateDefaultSubobject<UPerihelionGroundCoverComponent>(TEXT("GroundCover"));
	GroundCoverFar = CreateDefaultSubobject<UPerihelionGroundCoverComponent>(TEXT("GroundCoverFar"));
	GroundCoverFar->bFarTier = true;
	GroundPatch = CreateDefaultSubobject<UPerihelionGroundPatchComponent>(TEXT("GroundPatch"));
	GroundPatch->SetMobility(EComponentMobility::Movable);
	GroundPatch->SetupAttachment(Root);
	// At the body's own origin and orientation: its material works in the planet's own space.
	SeaSurface = CreateDefaultSubobject<UPerihelionSeaSurfaceComponent>(TEXT("SeaSurface"));
	SeaSurface->SetupAttachment(Root);
	GroundSurface = CreateDefaultSubobject<UPerihelionGroundSurfaceComponent>(TEXT("GroundSurface"));
	GroundSurface->SetupAttachment(Root);
}

void APerihelionBody::OnConstruction(const FTransform& Transform)
{
	Super::OnConstruction(Transform);
	Rebuild();
}

void APerihelionBody::Rebuild()
{
	DetailedSurface = nullptr;
	OrbitalSurface = nullptr;
	GlobeSurface = nullptr;
	SurfaceChunks.Reset();
	ScatterCollision.Reset();
	ActiveScatterBatches = 0;
	ScatterRadiusCm = 0.0;
	TArray<UActorComponent*> Old = GetComponentsByTag(UActorComponent::StaticClass(), GeneratedTag);
	for (UActorComponent* Component : Old)
	{
		Component->DestroyComponent();
	}
	if (!Definition)
	{
		SeaSurface->Configure(nullptr, nullptr);
		GroundSurface->Configure(nullptr, nullptr);
		return;
	}
	GlobeInstance = Definition->bGlobeLighting && Definition->TerrainMaterial && GetWorld()->IsGameWorld()
		? UMaterialInstanceDynamic::Create(Definition->TerrainMaterial, this) : nullptr;
	UMaterialInterface* Surface = GlobeInstance ? GlobeInstance.Get() : Definition->TerrainMaterial.Get();
	RingInstance = nullptr;
	if (Definition->RingMaterial)
	{
		UStaticMeshComponent* Disc = AddGenerated<UStaticMeshComponent>(this, Root, TEXT("Rings"));
		Disc->SetStaticMesh(LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Plane.Plane")));
		Disc->SetRelativeScale3D(FVector(Definition->RadiusM * 5.0));
		Disc->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Disc->SetCastShadow(false);
		Disc->bAffectDistanceFieldLighting = false;
		Disc->SetMaterial(0, Definition->RingMaterial);
		if (GetWorld()->IsGameWorld())
		{
			RingInstance = Disc->CreateDynamicMaterialInstance(0);
		}
	}
	if (Definition->TerrainMesh)
	{
		UStaticMeshComponent* Terrain = AddGenerated<UStaticMeshComponent>(this, Root, TEXT("Terrain"));
		GlobeSurface = Terrain;
		Terrain->SetStaticMesh(Definition->TerrainMesh);
		Terrain->SetRelativeScale3D(FVector(Definition->TerrainMeshScale));
		// A star lights the world; it must not shadow it or be lit by its own light.
		Terrain->SetCastShadow(!Definition->bIsStar);
		if (Definition->TerrainMaterial)
		{
			Terrain->SetMaterial(0, Surface);
		}
		// The Nanite terrain is only looked at; walking uses the collision chunks below.
		Terrain->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Terrain->bAffectDistanceFieldLighting = !Definition->bIsStar;
	}
	// With a near sea (UPerihelionSeaSurfaceComponent), the sphere is the far sea: the same water with a hole
	// cut in it where the near sea's grid lies, which its material instance is told every frame.
	const bool bSeaGrid = UPerihelionSeaSurfaceComponent::Wanted(Definition);
	if (Definition->OceanMesh && bSeaGrid)
	{
		UStaticMeshComponent* Sea = AddGenerated<UStaticMeshComponent>(this, Root, TEXT("Ocean"));
		Sea->SetStaticMesh(Definition->OceanMesh);
		OceanInstance = UMaterialInstanceDynamic::Create(Definition->OceanFarMaterial, this);
		OceanInstance->SetScalarParameterValue(TEXT("TideAmplitude"), Definition->TideAmplitudeM);
		Sea->SetMaterial(0, OceanInstance);
		Sea->SetBoundsScale(1.02f);
		Sea->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Sea->SetCastShadow(false);
		Sea->bAffectDistanceFieldLighting = false;
		Sea->SetCanEverAffectNavigation(false);
	}
	else if (Definition->OceanMesh)
	{
		UStaticMeshComponent* Sea = AddGenerated<UStaticMeshComponent>(this, Root, TEXT("Ocean"));
		Sea->SetStaticMesh(Definition->OceanMesh);
		if (Definition->OceanMaterial)
		{
			Sea->SetMaterial(0, Definition->OceanMaterial);
			if (Definition->TideAmplitudeM > 0.f)
			{
				OceanInstance = UMaterialInstanceDynamic::Create(Definition->OceanMaterial, this);
				OceanInstance->SetScalarParameterValue(TEXT("TideAmplitude"), Definition->TideAmplitudeM);
				Sea->SetMaterial(0, OceanInstance);
				// The material lifts the surface by the tide: keep the mesh from being culled at its rest size.
				Sea->SetBoundsScale(1.02f);
			}
		}
		Sea->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Sea->SetCastShadow(false);
		Sea->bAffectDistanceFieldLighting = false;
		Sea->SetCanEverAffectNavigation(false);
	}
	SeaSurface->Configure(bSeaGrid ? Definition.Get() : nullptr, bSeaGrid ? OceanInstance.Get() : nullptr);
	if (Definition->StreamMesh)
	{
		UStaticMeshComponent* Streams = AddGenerated<UStaticMeshComponent>(this, Root, TEXT("Streams"));
		Streams->SetStaticMesh(Definition->StreamMesh);
		if (Definition->StreamMaterial)
		{
			Streams->SetMaterial(0, Definition->StreamMaterial);
		}
		Streams->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Streams->SetCastShadow(false);
		Streams->bAffectDistanceFieldLighting = false;
		Streams->SetCanEverAffectNavigation(false);
	}
	if (Definition->AuroraMaterial)
	{
		// One sphere bounding the curtains: the material marches through the air inside it (M_Aurora). The
		// engine's sphere is faceted, so it is made a little larger than the curtains' top to hold them whole.
		UStaticMesh* Sphere = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Sphere.Sphere"));
		if (Sphere)
		{
			const double TopM = Definition->AuroraAltitudeM + Definition->AuroraHeightM;
			const double ContainerM = (Definition->RadiusM + TopM) * 1.04;
			UStaticMeshComponent* Glow = AddGenerated<UStaticMeshComponent>(this, Root, TEXT("Aurora"));
			Glow->SetStaticMesh(Sphere);
			Glow->SetMaterial(0, Definition->AuroraMaterial);
			Glow->SetRelativeScale3D(FVector(ContainerM * 100.0 / 50.0));
			Glow->SetCustomPrimitiveDataFloat(0, float(ContainerM));
			Glow->SetCustomPrimitiveDataFloat(1, float(Definition->RadiusM));
			Glow->SetCustomPrimitiveDataFloat(2, Definition->AuroraAltitudeM);
			Glow->SetCustomPrimitiveDataFloat(3, float(TopM));
			Glow->SetCollisionEnabled(ECollisionEnabled::NoCollision);
			Glow->SetCastShadow(false);
			Glow->bAffectDistanceFieldLighting = false;
			Glow->bAffectDynamicIndirectLighting = false;
			Glow->SetCanEverAffectNavigation(false);
		}
	}
	// With a near ground (UPerihelionGroundSurfaceComponent), only the chunks near the camera's hole
	// use the masked material (TerrainFarMaterial); every other chunk stays opaque Nanite.
	const bool bGroundGrid = UPerihelionGroundSurfaceComponent::Wanted(Definition) && !Definition->TerrainChunks.IsEmpty();
	TerrainInstance = bGroundGrid ? UMaterialInstanceDynamic::Create(Definition->TerrainFarMaterial, this) : nullptr;
	if (GetWorld()->IsGameWorld() && Definition->OrbitalTerrain && !Definition->TerrainChunks.IsEmpty()
		&& Surface && !FParse::Param(FCommandLine::Get(), TEXT("PerihelionFullTerrain")))
	{
		DetailedSurface = AddGenerated<USceneComponent>(this, Root, TEXT("DetailedSurface"));
		OrbitalSurface = AddGenerated<UStaticMeshComponent>(this, Root, TEXT("OrbitalSurface"));
		OrbitalSurface->SetVisibility(false);
		OrbitalSurface->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		OrbitalSurface->SetCanEverAffectNavigation(false);
		OrbitalSurface->SetStaticMesh(Definition->OrbitalTerrain);
		OrbitalSurface->SetMaterial(0, Surface);
		OrbitalSurface->SetDefaultCustomPrimitiveDataFloat(0, FPerihelionTerrain::ReliefIsGeometry() ? 1.f : 0.55f);
	}
	SurfaceChunks.Reserve(Definition->TerrainChunks.Num());
	for (UStaticMesh* Chunk : Definition->TerrainChunks)
	{
		if (!Chunk)
		{
			continue;
		}
		UStaticMeshComponent* Piece = AddGenerated<UStaticMeshComponent>(this, DetailedSurface ? DetailedSurface.Get() : Root.Get(), TEXT("TerrainChunk"));
		Piece->SetStaticMesh(Chunk);
		if (Definition->TerrainMaterial)
		{
			Piece->SetMaterial(0, Surface);
		}
		else if (TerrainInstance)
		{
			Piece->SetMaterial(0, TerrainInstance);
		}
		Piece->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Piece->SetCastShadow(true);
		Piece->bAffectDistanceFieldLighting = true;
		Piece->SetCanEverAffectNavigation(false);
		// The terrain material's ReliefShade: full where its relief is geometry, gentler where
		// (on the Mac, in play) it is only shading.
		Piece->SetDefaultCustomPrimitiveDataFloat(0, FPerihelionTerrain::ReliefIsGeometry() ? 1.f : 0.55f);
		SurfaceChunks.Add(Piece);
	}
	GroundSurface->Configure(bGroundGrid ? Definition.Get() : nullptr, TerrainInstance, SurfaceChunks);
	for (UStaticMesh* Chunk : Definition->CollisionChunks)
	{
		if (!Chunk)
		{
			continue;
		}
		UStaticMeshComponent* Collider = AddGenerated<UStaticMeshComponent>(this, Root, TEXT("Ground"));
		Collider->SetStaticMesh(Chunk);
		Collider->SetVisibility(false);
		Collider->SetHiddenInGame(true);
		Collider->SetCastShadow(false);
		Collider->bAffectDistanceFieldLighting = false;
		Collider->SetCollisionProfileName(UCollisionProfile::BlockAll_ProfileName);
		Collider->SetCanEverAffectNavigation(false);
	}
	for (const FPerihelionScatterBatch& Batch : Definition->Scatter)
	{
		if (!Batch.Mesh || Batch.Instances.IsEmpty())
		{
			continue;
		}
		UInstancedStaticMeshComponent* Instances = AddGenerated<UInstancedStaticMeshComponent>(this, Root, TEXT("Scatter"));
		// Instance transforms are fixed in body space. Keep their enclosing local
		// box so each orbit/rebase can transform it once per batch. Individual
		// instance culling and the physics transforms still use the original data.
		Instances->SetUseConservativeBounds(true);
		if (!Batch.bCollision || (GetWorld()->IsGameWorld() && !GetWorld()->GetNavigationSystem()))
		{
			// Avoid a second pass over the batch to compute navigation bounds.
			Instances->SetCanEverAffectNavigation(false);
		}
		Instances->SetStaticMesh(Batch.Mesh);
		if (Batch.Material)
		{
			for (int32 Slot = 0; Slot < Batch.Mesh->GetStaticMaterials().Num(); ++Slot)
			{
				Instances->SetMaterial(Slot, Batch.Material);
			}
		}
		Instances->SetCollisionEnabled(Batch.bCollision ? ECollisionEnabled::QueryAndPhysics : ECollisionEnabled::NoCollision);
		if (Batch.bCollision)
		{
			Instances->SetCollisionProfileName(UCollisionProfile::BlockAll_ProfileName);
			// Restrict streaming to worlds that already build their solid ground
			// locally. Keep full collision in the editor and for global trace tools.
			if (GetWorld()->IsGameWorld() && !Definition->TerrainChunks.IsEmpty() && Definition->CollisionChunks.IsEmpty()
				&& !FParse::Param(FCommandLine::Get(), TEXT("PerihelionFullScatterCollision")))
			{
				ScatterCollision.Add(Instances);
				++ActiveScatterBatches;
				const FBoxSphereBounds MeshBounds = Batch.Mesh->GetBounds();
				for (const FTransform& Transform : Batch.Instances)
				{
					const FBoxSphereBounds Bounds = MeshBounds.TransformBy(Transform);
					ScatterRadiusCm = FMath::Max(ScatterRadiusCm, Bounds.Origin.Size() + Bounds.SphereRadius);
				}
			}
		}
		if (Batch.CullDistanceM > 0.f)
		{
			Instances->SetCullDistances(0, FMath::RoundToInt32(Batch.CullDistanceM * 100.f));
		}
		Instances->AddInstances(Batch.Instances, false, false, false);
	}
}

void APerihelionBody::UpdateScatterCollision(float DeltaTime)
{
	if (ScatterCollision.IsEmpty())
	{
		return;
	}
	// Moving a distant planet otherwise teleports every individual rock in
	// Chaos each tick. Keep visuals attached and only stream the physics.
	const auto* Frames = GetWorld()->GetSubsystem<UPerihelionFrameSubsystem>();
	if (!Frames)
	{
		return;
	}
	double Closest = TNumericLimits<double>::Max();
	for (const TWeakObjectPtr<UObject>& Weak : Frames->GetRiders())
	{
		if (const AActor* Rider = Cast<AActor>(Weak.Get()))
		{
			const FVector Start = Rider->GetActorLocation();
			const FVector End = Start + CastChecked<IPerihelionFrameRider>(Weak.Get())->GetFrameVelocity() * DeltaTime;
			Closest = FMath::Min(Closest, FMath::PointDistToSegment(GetActorLocation(), Start, End));
		}
	}
	// No rider yet, or a teleport directly to the surface: restore everything
	// in one go. During flight spread the work well outside the solid surface.
	const double Inner = FMath::Max(ShellRadiusCm(), ScatterRadiusCm + 200000.0);
	const bool bImmediate = Closest == TNumericLimits<double>::Max() || Closest <= Inner;
	const int32 Previous = ActiveScatterBatches;
	if (bImmediate || Closest < Inner + 300000.0)
	{
		const int32 Target = bImmediate ? ScatterCollision.Num() : FMath::Min(ActiveScatterBatches + 1, ScatterCollision.Num());
		while (ActiveScatterBatches < Target)
		{
			ScatterCollision[ActiveScatterBatches++]->SetCollisionProfileName(UCollisionProfile::BlockAll_ProfileName);
		}
	}
	else if (Closest > Inner + 500000.0 && ActiveScatterBatches > 0)
	{
		ScatterCollision[--ActiveScatterBatches]->SetCollisionProfileName(UCollisionProfile::NoCollision_ProfileName);
	}
	if (Previous != ActiveScatterBatches && (ActiveScatterBatches == 0 || ActiveScatterBatches == ScatterCollision.Num()))
	{
		UE_LOG(LogTemp, Display, TEXT("Perihelion scatter collision: %s %d/%d batches"), *BodyId().ToString(), ActiveScatterBatches, ScatterCollision.Num());
	}
}

void APerihelionBody::UpdateGlobeLight(const FVector& ToStar)
{
	const FVector Local = GetActorQuat().UnrotateVector(ToStar);
	const FLinearColor Direction(Local.X, Local.Y, Local.Z);
	if (GlobeInstance)
	{
		GlobeInstance->SetVectorParameterValue(TEXT("SunLocal"), Direction);
	}
	if (RingInstance)
	{
		RingInstance->SetVectorParameterValue(TEXT("SunLocal"), Direction);
	}
}

void APerihelionBody::BeginPlay()
{
	Super::BeginPlay();
	// The body's visible parts are put together in OnConstruction, which the editor runs for every
	// actor it loads. A packaged game does not: there the level arrives as it was saved, and the
	// packaged build of 2026-10-13 started with most of the planet's ground missing. So the parts
	// are assembled here as well, whatever came with the level.
	if (Definition)
	{
		Rebuild();
		int32 Meshes = 0;
		for (const UStaticMesh* Chunk : Definition->TerrainChunks)
		{
			Meshes += Chunk ? 1 : 0;
		}
		TInlineComponentArray<UStaticMeshComponent*> Parts(this);
		UE_LOG(LogTemp, Display, TEXT("Perihelion body %s: %d of %d terrain meshes loaded, %d mesh components"), *BodyId().ToString(), Meshes,
			Definition->TerrainChunks.Num(), Parts.Num());
	}
	// Whether the relief is geometry is only known for sure once the game is running (a photograph
	// switches it on from the command line): tell every piece of terrain again.
	ReliefChanged();
	if (UPerihelionFrameSubsystem* Frames = GetWorld()->GetSubsystem<UPerihelionFrameSubsystem>())
	{
		Frames->RegisterBody(this);
	}
}

void APerihelionBody::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	if (UWorld* World = GetWorld())
	{
		if (UPerihelionFrameSubsystem* Frames = World->GetSubsystem<UPerihelionFrameSubsystem>())
		{
			Frames->UnregisterBody(this);
		}
	}
	Super::EndPlay(EndPlayReason);
}

bool APerihelionBody::GroundReady() const
{
	const bool bNeedsPatch = Definition && !Definition->TerrainChunks.IsEmpty() && Definition->CollisionChunks.IsEmpty();
	return GroundCover->IsSettled() && GroundCoverFar->IsSettled() && (!bNeedsPatch || GroundPatch->IsBuilt());
}

void APerihelionBody::UpdateTerrainView(double DistanceCm, double TanHalfFov, bool bParkOnly)
{
	if (!OrbitalSurface || !DetailedSurface)
	{
		return;
	}
	// Hysteresis in both range and apparent diameter. A narrow lens needs the
	// full surface earlier. Never switch within reach of the near-ground grid.
	const bool bWasFar = OrbitalSurface->IsVisible();
	const double Radius = RadiusCm();
	const bool bFar = DistanceCm > Radius * (bWasFar ? 10.0 : 13.0)
		&& DistanceCm * TanHalfFov > Radius * (bWasFar ? 6.0 : 8.0);
	if (bWasFar == bFar || (bParkOnly && !bFar))
	{
		return;
	}
	CSV_SCOPED_TIMING_STAT_GLOBAL(PlanetLOD);
	// Hiding alone still propagates every orbit update through thousands of
	// components. Park only the non-colliding mesh subtree while out of use.
	if (bFar)
	{
		DetailedSurface->SetVisibility(false, true);
		DetailedSurface->DetachFromComponent(FDetachmentTransformRules::KeepWorldTransform);
	}
	else
	{
		DetailedSurface->AttachToComponent(Root, FAttachmentTransformRules::SnapToTargetIncludingScale);
		DetailedSurface->SetVisibility(true, true);
	}
	OrbitalSurface->SetVisibility(bFar);
	UE_LOG(LogTemp, Display, TEXT("Perihelion terrain: %s %s (%d chunks)"),
		*BodyId().ToString(), bFar ? TEXT("orbital") : TEXT("detail"), Definition->TerrainChunks.Num());
}

void APerihelionBody::SetCastsShadows(const bool bCast)
{
	if (!Definition || Definition->bIsStar)
	{
		return;
	}
	if (GlobeSurface)
	{
		GlobeSurface->SetCastShadow(bCast);
	}
	if (OrbitalSurface)
	{
		OrbitalSurface->SetCastShadow(bCast);
	}
	for (UStaticMeshComponent* Piece : SurfaceChunks)
	{
		Piece->SetCastShadow(bCast);
	}
}

void APerihelionBody::ReliefChanged()
{
	const float ReliefShade = FPerihelionTerrain::ReliefIsGeometry() ? 1.f : 0.55f;
	if (OrbitalSurface)
	{
		OrbitalSurface->SetCustomPrimitiveDataFloat(0, ReliefShade);
	}
	for (UStaticMeshComponent* Piece : SurfaceChunks)
	{
		Piece->SetCustomPrimitiveDataFloat(0, ReliefShade);
	}
	// What grows on the ground stands at the relief's height: grow it again.
	GroundCover->Regrow();
	GroundCoverFar->Regrow();
	GroundPatch->Forget();
}

double APerihelionBody::TideM(const FVector& WorldPosition) const
{
	if (!Definition || Definition->TideAmplitudeM <= 0.f || TideDirection.IsZero())
	{
		return 0.0;
	}
	// The same bulge the sea's material draws: high under the moon and opposite it, low between.
	const double Toward = FVector::DotProduct(GetActorTransform().InverseTransformPosition(WorldPosition).GetSafeNormal(), TideDirection);
	return Definition->TideAmplitudeM * (1.5 * Toward * Toward - 0.5);
}

void APerihelionBody::SetTide(const FVector& LocalDirection)
{
	TideDirection = LocalDirection.GetSafeNormal();
	if (OceanInstance)
	{
		OceanInstance->SetVectorParameterValue(TEXT("MoonDir"), FLinearColor(LocalDirection.X, LocalDirection.Y, LocalDirection.Z, 0.f));
	}
	SeaSurface->SetTide(LocalDirection);
	if (Definition && Definition->TideCollection)
	{
		UKismetMaterialLibrary::SetVectorParameterValue(this, Definition->TideCollection, TEXT("MoonTide"),
			FLinearColor(static_cast<float>(TideDirection.X), static_cast<float>(TideDirection.Y), static_cast<float>(TideDirection.Z), Definition->TideAmplitudeM));
	}
}

double APerihelionBody::SeaSurfaceM(const FVector& WorldPosition) const
{
	const double Tide = TideM(WorldPosition);
	if (!SeaSurface || !SeaSurface->IsDrawn())
	{
		return Tide;
	}
	const FVector Up = GetActorTransform().InverseTransformPosition(WorldPosition).GetSafeNormal();
	return Tide + SeaSurface->WaveHeightM(Up, Tide);
}

FName APerihelionBody::BodyId() const
{
	return Definition ? Definition->BodyId : NAME_None;
}

double APerihelionBody::RadiusCm() const
{
	return Definition ? Definition->RadiusM * 100.0 : 0.0;
}

double APerihelionBody::InfluenceRadiusCm() const
{
	return Definition ? Definition->InfluenceRadiusM * 100.0 : 0.0;
}

double APerihelionBody::ShellRadiusCm() const
{
	return Definition ? Definition->ShellRadiusM() * 100.0 : 0.0;
}

FVector APerihelionBody::GravityAt(const FVector& WorldPosition) const
{
	if (!Definition || Definition->SurfaceGravity <= 0.0)
	{
		return FVector::ZeroVector;
	}
	const FVector ToCentreM = (GetActorLocation() - WorldPosition) / 100.0;
	const PerihelionSim::Vec G = PerihelionSim::Gravity({ToCentreM.X, ToCentreM.Y, ToCentreM.Z}, Definition->RadiusM, Definition->SurfaceGravity, Definition->MaxGravity);
	return FVector(G.x, G.y, G.z) * 100.0;
}

double APerihelionBody::AltitudeCm(const FVector& WorldPosition) const
{
	return FVector::Dist(WorldPosition, GetActorLocation()) - RadiusCm();
}
