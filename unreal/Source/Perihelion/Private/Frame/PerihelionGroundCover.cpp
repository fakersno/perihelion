#include "Frame/PerihelionGroundCover.h"
#include "Misc/ScopeExit.h"

#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "Frame/PerihelionBody.h"
#include "Frame/PerihelionBodyDefinition.h"
#include "Kismet/GameplayStatics.h"

namespace
{
	// Target cell edge on the ground. 32 m keeps component counts low while streaming smoothly.
	constexpr double TargetCellM = 32.0;
	constexpr double FarCellM = 128.0;
	// Cells grown per frame: growing is spread out so walking never hitches.
	// Cells are grown nearest first for a few milliseconds each frame, at least GrowPerFrame of them.
	// When there are none at all (arriving somewhere), far longer: a moment's pause on arrival is
	// better than watching the grass come in ring by ring for ten seconds afterwards.
	constexpr int32 GrowPerFrame = 2;
	constexpr double GrowSecondsPerFrame = 0.004;
	constexpr double GrowSecondsOnArrival = 1.5;
	constexpr int32 MaxPooled = 1200;

	bool InTier(const FPerihelionGroundCoverRule& Rule, bool bFar)
	{
		return Rule.bFar == bFar && Rule.Mesh && Rule.DensityPerM2 > 0.f;
	}

	const FVector FaceN[6] = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
	const FVector FaceU[6] = {{0, 1, 0}, {0, 0, 1}, {0, 0, 1}, {1, 0, 0}, {1, 0, 0}, {0, 1, 0}};
	const FVector FaceV[6] = {{0, 0, 1}, {0, 1, 0}, {1, 0, 0}, {0, 0, 1}, {0, 1, 0}, {1, 0, 0}};
}

UPerihelionGroundCoverComponent::UPerihelionGroundCoverComponent()
{
	PrimaryComponentTick.bCanEverTick = true;
	PrimaryComponentTick.TickInterval = 0.f;
}

FIntVector UPerihelionGroundCoverComponent::AddressOf(const FVector& D) const
{
	const FVector A = D.GetAbs();
	int32 Face;
	if (A.X >= A.Y && A.X >= A.Z) { Face = D.X > 0 ? 0 : 1; }
	else if (A.Y >= A.Z) { Face = D.Y > 0 ? 2 : 3; }
	else { Face = D.Z > 0 ? 4 : 5; }
	const double Along = FVector::DotProduct(D, FaceN[Face]);
	// Undo the tan() warp so cells are nearly equal in size across the face.
	const double U = FMath::Atan(FVector::DotProduct(D, FaceU[Face]) / Along) * 4.0 / UE_DOUBLE_PI;
	const double V = FMath::Atan(FVector::DotProduct(D, FaceV[Face]) / Along) * 4.0 / UE_DOUBLE_PI;
	const int32 I = FMath::Clamp(FMath::FloorToInt32((U + 1.0) * 0.5 * CellsPerFace), 0, CellsPerFace - 1);
	const int32 J = FMath::Clamp(FMath::FloorToInt32((V + 1.0) * 0.5 * CellsPerFace), 0, CellsPerFace - 1);
	return FIntVector(Face, I, J);
}

void UPerihelionGroundCoverComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);
	const APerihelionBody* Body = Cast<APerihelionBody>(GetOwner());
	const UPerihelionBodyDefinition* D = Body ? Body->Definition.Get() : nullptr;
	const APlayerCameraManager* Camera = UGameplayStatics::GetPlayerCameraManager(this, 0);
	if (!D || !D->GroundCover.ContainsByPredicate([this](const FPerihelionGroundCoverRule& Rule) { return InTier(Rule, bFarTier); }))
	{
		if (!Cells.IsEmpty())
		{
			Regrow();
		}
		bHaveLast = false;
		bSettled = true;
		return;
	}
	if (!Camera)
	{
		bSettled = true;
		return;
	}
	const double RadiusCm = D->RadiusM * 100.0;
	CellsPerFace = FMath::Max(1, FMath::RoundToInt32(UE_DOUBLE_HALF_PI * D->RadiusM / (bFarTier ? FarCellM : TargetCellM)));
	CellSizeCm = UE_DOUBLE_HALF_PI * RadiusCm / CellsPerFace;

	const FTransform BodyPose = Body->GetActorTransform();
	const FVector Local = BodyPose.InverseTransformPosition(Camera->GetCameraLocation());
	const double Reach = (bFarTier ? D->GroundCoverFarRadiusM : D->GroundCoverRadiusM) * 100.0;
	// Only a fully settled, unchanged footprint can skip enumeration. Retired
	// cells must still age out and pending growth must continue at rest.
	if (bCanReuseFootprint && bHaveLast && Local == LastLocal && Reach == LastReach
		&& RadiusCm == LastRadius && D == LastDefinition.Get())
	{
		return;
	}
	LastReach = Reach;
	LastRadius = RadiusCm;
	LastDefinition = D;
	double Altitude = Local.Size() - RadiusCm;
	if (D->Terrain.bMatchTerrainTriangles && !Local.IsNearlyZero())
	{
		// A plateau can be higher than the entire near-cover draw radius.
		Altitude -= FPerihelionTerrain::HeightM(D->Terrain, D->RadiusM, Local.GetSafeNormal()) * 100.;
	}
	++Pass;
	int32 Waiting = 0;
	ON_SCOPE_EXIT
	{
		LastLocal = Local;
		bHaveLast = true;
		bSettled = Waiting == 0;
	};
	// Above the reach nothing is close enough to see: let everything go.
	if (Altitude < Reach * 1.5)
	{
		const FVector Up = Local.GetSafeNormal();
		FVector TangentA, TangentB;
		Up.FindBestAxisVectors(TangentA, TangentB);
		const int32 Steps = FMath::CeilToInt32(Reach / CellSizeCm);
		int32 Grown = 0;
		// "Arriving": nothing grown yet and the camera not travelling (a start, a teleport, a landing).
		const bool bArrived = Cells.IsEmpty() && (!bHaveLast || FVector::DistSquared(Local, LastLocal) < FMath::Square(300.0));
		const double Until = FPlatformTime::Seconds() + (bArrived ? GrowSecondsOnArrival : GrowSecondsPerFrame);
		// Nearest first, so the ground under your feet fills in before the ring's edge.
		for (int32 Ring = 0; Ring <= Steps; ++Ring)
		{
			for (int32 X = -Ring; X <= Ring; ++X)
			{
				for (int32 Y = -Ring; Y <= Ring; ++Y)
				{
					if (FMath::Max(FMath::Abs(X), FMath::Abs(Y)) != Ring)
					{
						continue;
					}
					const FVector Offset = (TangentA * X + TangentB * Y) * CellSizeCm;
					if (Offset.Size() > Reach + CellSizeCm)
					{
						continue;
					}
					const FIntVector Address = AddressOf((Up * RadiusCm + Offset).GetSafeNormal());
					FCell& Cell = Cells.FindOrAdd(Address);
					if (Cell.Seen == 0 && (Grown < GrowPerFrame || FPlatformTime::Seconds() < Until))
					{
						GrowCell(Address, Cell);
						++Grown;
						Cell.Seen = Pass;
					}
					else if (Cell.Seen != 0)
					{
						Cell.Seen = Pass;
					}
					else
					{
						++Waiting;
					}
				}
			}
		}
	}
	bCanReuseFootprint = Waiting == 0;
	for (auto It = Cells.CreateIterator(); It; ++It)
	{
		// Cells that were asked for but not grown yet (Seen == 0) are simply forgotten too.
		if (It.Value().Seen + 30 < Pass || It.Value().Seen == 0)
		{
			DropCell(It.Value());
			It.RemoveCurrent();
		}
		else if (It.Value().Seen != Pass)
		{
			bCanReuseFootprint = false;
		}
	}
}

void UPerihelionGroundCoverComponent::GrowCell(const FIntVector& Address, FCell& Cell)
{
	const APerihelionBody* Body = CastChecked<APerihelionBody>(GetOwner());
	const UPerihelionBodyDefinition& D = *Body->Definition;
	const int32 Face = Address.X;
	const double CellAreaM2 = FMath::Square(CellSizeCm / 100.0);
	constexpr int32 Lattice = 17;
	auto Coordinate = [this](int32 Axis, int32 Index)
	{
		return FMath::Tan(((Axis + static_cast<double>(Index) / (Lattice - 1)) / CellsPerFace * 2.0 - 1.0) * UE_DOUBLE_PI / 4.0);
	};
	auto Direction = [Face](double U, double V)
	{
		return (FaceN[Face] + FaceU[Face] * U + FaceV[Face] * V).GetSafeNormal();
	};
	// Reject empty cells at the same centre sample as before, without evaluating the full lattice.
	const FVector CellDir = Direction(Coordinate(Address.Y, Lattice / 2), Coordinate(Address.Z, Lattice / 2));
	if (FPerihelionTerrain::Ice(D.Terrain, CellDir) > 0.4 || FPerihelionTerrain::InsidePlateau(D.Terrain, D.RadiusM, CellDir, 0.35))
	{
		return;
	}
	const double CellMoisture = FPerihelionTerrain::Moisture(D.Terrain, CellDir);
	const double CellCover = FPerihelionTerrain::Cover(D.Terrain, CellDir);
	TArray<int32, TInlineAllocator<64>> Rules;
	double LowestM = TNumericLimits<double>::Max();
	for (int32 RuleIndex = 0; RuleIndex < D.GroundCover.Num(); ++RuleIndex)
	{
		const FPerihelionGroundCoverRule& Rule = D.GroundCover[RuleIndex];
		if (InTier(Rule, bFarTier) && CellMoisture >= Rule.MoistureMin && CellMoisture <= Rule.MoistureMax
			&& CellCover >= Rule.CoverMin && CellCover <= Rule.CoverMax)
		{
			Rules.Add(RuleIndex);    // original order and original random seeds
			LowestM = FMath::Min(LowestM, static_cast<double>(Rule.AltitudeMinM));
		}
	}
	if (Rules.IsEmpty())
	{
		return;
	}

	// Every plant reads its position and slope from this shared lattice.
	double U[Lattice];
	FVector Ground[Lattice][Lattice];
	double MaxRadiusSq = 0.0;
	double MinProjection = TNumericLimits<double>::Max();
	for (int32 I = 0; I < Lattice; ++I)
	{
		U[I] = Coordinate(Address.Y, I);
	}
	for (int32 J = 0; J < Lattice; ++J)
	{
		const double V = Coordinate(Address.Z, J);
		for (int32 I = 0; I < Lattice; ++I)
		{
			Ground[J][I] = FPerihelionTerrain::SurfacePointCm(D, Direction(U[I], V), false);
			MaxRadiusSq = FMath::Max(MaxRadiusSq, Ground[J][I].SizeSquared());
			MinProjection = FMath::Min(MinProjection, FVector::DotProduct(Ground[J][I], CellDir));
		}
	}
	// A bilinear combination cannot have a greater radius than its largest corner.
	// Skip submerged cells only when every rule fails, allowing a millimetre for roundoff.
	const double DatumCm = D.RadiusM * 100.0;
	const double MaxRadius = FMath::Sqrt(MaxRadiusSq);
	if (MaxRadius + 0.1 < DatumCm + LowestM * 100.0)
	{
		return;
	}
	const bool bLift = D.MicroRelief > 0.f && FPerihelionTerrain::ReliefStandsUp(D);
	struct FCellBatch
	{
		UStaticMesh* Mesh = nullptr;
		UMaterialInterface* Material = nullptr;
		bool bCastShadow = false;
		TArray<FTransform> Instances;
	};
	TArray<FCellBatch> Batches;
	for (int32 RuleIndex : Rules)
	{
		const FPerihelionGroundCoverRule& Rule = D.GroundCover[RuleIndex];
		// Bound every bilinear sample, including points between lattice nodes.
		// Projection onto a unit direction is a lower bound on radius and
		// interpolates linearly. Skip whole reef layers on land and vice versa.
		// The independent per-rule seed keeps accepted instances unchanged.
		if (MinProjection - 0.1 > DatumCm + Rule.AltitudeMaxM * 100.0
			|| MaxRadius + 0.1 < DatumCm + Rule.AltitudeMinM * 100.0)
		{
			continue;
		}
		FRandomStream Random(HashCombine(HashCombine(GetTypeHash(Address), D.Terrain.Seed), RuleIndex * 7919));
		// Sparse things (one boulder to several cells) still appear: the fraction is a chance.
		const double Expected = Rule.DensityPerM2 * CellAreaM2;
		const int32 Count = FMath::FloorToInt32(Expected) + (Random.FRand() < Expected - FMath::FloorToDouble(Expected) ? 1 : 0);
		if (Count <= 0)
		{
			continue;
		}
		const double MinUp = FMath::Cos(FMath::DegreesToRadians(Rule.MaxSlopeDeg));
		const double MaxUp = FMath::Cos(FMath::DegreesToRadians(Rule.MinSlopeDeg));
		const double MeshHeightCm = Rule.Mesh->GetBounds().BoxExtent.Z * 2.0;
		FCellBatch* Batch = Batches.FindByPredicate([&](const FCellBatch& Entry)
		{
			return Entry.Mesh == Rule.Mesh && Entry.Material == Rule.Material && Entry.bCastShadow == Rule.bCastShadow;
		});
		if (!Batch)
		{
			Batch = &Batches.AddDefaulted_GetRef();
			Batch->Mesh = Rule.Mesh;
			Batch->Material = Rule.Material;
			Batch->bCastShadow = Rule.bCastShadow;
		}
		Batch->Instances.Reserve(Batch->Instances.Num() + Count);
		for (int32 Index = 0; Index < Count; ++Index)
		{
			const double FU = Random.FRand() * (Lattice - 1), FV = Random.FRand() * (Lattice - 1);
			// Preserve the seed stream even for rejected samples. Defer the
			// scale distribution's two powers until a placement survives.
			const float ScaleSample = Random.FRand();
			const float Yaw = Random.FRandRange(0.f, 360.f);
			const float Chance = Random.FRand();
			const FVector Tilt(Random.FRandRange(-1.f, 1.f), Random.FRandRange(-1.f, 1.f), 0.f);
			const int32 I = FMath::Min(static_cast<int32>(FU), Lattice - 2), J = FMath::Min(static_cast<int32>(FV), Lattice - 2);
			const double A = FU - I, B = FV - J;
			const FVector P00 = Ground[J][I], P10 = Ground[J][I + 1], P01 = Ground[J + 1][I], P11 = Ground[J + 1][I + 1];
			const FVector Position0 = FMath::Lerp(FMath::Lerp(P00, P10, A), FMath::Lerp(P01, P11, A), B);
			const FVector Dir = Position0.GetSafeNormal();
			FVector Normal = FVector::CrossProduct(P10 - P00, P01 - P00).GetSafeNormal();
			if (FVector::DotProduct(Normal, Dir) < 0.0)
			{
				Normal = -Normal;
			}
			const double Upness = FVector::DotProduct(Normal, Dir);
			const double AltitudeM = (Position0.Size() - DatumCm) / 100.0;
			if (Upness < MinUp || Upness > MaxUp || AltitudeM < Rule.AltitudeMinM || AltitudeM > Rule.AltitudeMaxM)
			{
				continue;
			}
			if (Rule.PatchCoverage < 1.f)
			{
				// Soft-edged patches: plants thin out toward a patch's edge instead of stopping at a line.
				const double Patch = FPerihelionTerrain::Patch(D.Terrain, Rule.PatchFrequency, RuleIndex + 1, Dir);
				if (Patch - (1.0 - Rule.PatchCoverage) < Chance * 0.18)
				{
					continue;
				}
			}
			// The lattice is the terrain mesh; the material raises the ground over it by its micro
			// relief (along the mesh's normal, so further in height the steeper the slope).
			const double Flow = D.StreamMesh ? FPerihelionTerrain::FlowAsShaded(D.Terrain, Dir) : 0.0;
			if (Flow > 0.66)
			{
				continue;        // a stream's bed is washed clean
			}
			const double ReliefCm = !bLift ? 0.0 : D.MicroRelief * 100.0 / FMath::Max(Upness, 0.6)
				* FPerihelionTerrain::MicroReliefM(Position0 / 100.0, FPerihelionTerrain::Cover(D.Terrain, Dir), FPerihelionTerrain::Ice(D.Terrain, Dir), AltitudeM, Flow);
			const float Scale = Rule.ScaleMin * FMath::Pow(Rule.ScaleMax / FMath::Max(Rule.ScaleMin, 0.001f), FMath::Pow(ScaleSample, Rule.ScalePower));
			const FVector Foot = D.Terrain.bMatchTerrainTriangles ? FPerihelionTerrain::SurfacePointCm(D, Dir, false) : Position0;
			const FVector Position = Foot + Dir * (ReliefCm - Rule.SinkCm - Rule.SinkFraction * MeshHeightCm * Scale);
			// Plants grow up, leaning a little with the slope; stones lie on it, each tipped its own way.
			const FVector Up = FMath::Lerp(Dir, Normal, static_cast<double>(Rule.AlignToGround)).GetSafeNormal();
			const FQuat Rotation = FRotationMatrix::MakeFromZ(Up).ToQuat() * FQuat(FVector::UpVector, FMath::DegreesToRadians(Yaw))
				* FQuat(Tilt.GetSafeNormal(UE_SMALL_NUMBER, FVector::ForwardVector), FMath::DegreesToRadians(Rule.RandomTiltDeg) * Tilt.Size() * 0.7);
			Batch->Instances.Add(FPerihelionTerrain::Seat(Rule.Mesh, Rotation, Position, Scale));
		}
	}
	for (const FCellBatch& Batch : Batches)
	{
		if (Batch.Instances.IsEmpty())
		{
			continue;
		}
		UInstancedStaticMeshComponent* Component = nullptr;
		while (!Pool.IsEmpty() && !Component)
		{
			Component = Pool.Pop().Get();
			if (Component)
			{
				Component->AttachToComponent(GetOwner()->GetRootComponent(), FAttachmentTransformRules::SnapToTargetNotIncludingScale);
			}
		}
		if (!Component)
		{
			Component = NewObject<UInstancedStaticMeshComponent>(GetOwner());
			Component->SetMobility(EComponentMobility::Movable);
			Component->SetCollisionEnabled(ECollisionEnabled::NoCollision);
			Component->SetCanEverAffectNavigation(false);
			Component->bAffectDistanceFieldLighting = false;
			Component->SetupAttachment(GetOwner()->GetRootComponent());
			Component->RegisterComponent();
		}
		Component->SetStaticMesh(Batch.Mesh);
		Component->EmptyOverrideMaterials();
		if (Batch.Material)
		{
			for (int32 Slot = 0; Slot < Batch.Mesh->GetStaticMaterials().Num(); ++Slot)
			{
				Component->SetMaterial(Slot, Batch.Material);
			}
		}
		Component->SetCastShadow(Batch.bCastShadow);
		// What grows on the ground is left out of the ray tracing scene: the reflections and bounce light
		// cannot make out a blade, and a ring of hundreds of thousands of instances there was the
		// costliest thing in the frame (Epic's guide: under 100,000 instances, and grass first to go).
		Component->SetVisibleInRayTracing(false);
		// Grass moves in the wind (its material carries each blade); past forty metres it stands
		// still, where the movement is smaller than a pixel and its cost is not.
		Component->SetWorldPositionOffsetDisableDistance(4000);
		Component->AddInstances(Batch.Instances, false, false, false);
		Component->SetVisibility(true);
		Cell.Components.Add(Component);
	}
}

void UPerihelionGroundCoverComponent::Regrow()
{
	bCanReuseFootprint = false;
	for (TPair<FIntVector, FCell>& Entry : Cells)
	{
		DropCell(Entry.Value);
	}
	Cells.Reset();
}

void UPerihelionGroundCoverComponent::DropCell(FCell& Cell)
{
	for (UInstancedStaticMeshComponent* Component : Cell.Components)
	{
		if (Component)
		{
			Component->ClearInstances();
			Component->SetVisibility(false);
			// Set aside, it lets go of the planet: an attached component is moved every time the
			// planet is, used or not, and there can be thousands waiting here.
			Component->DetachFromComponent(FDetachmentTransformRules::KeepRelativeTransform);
			if (Pool.Num() < MaxPooled)
			{
				Pool.Add(Component);
			}
			else
			{
				Component->DestroyComponent();
			}
		}
	}
	Cell.Components.Reset();
}
