#include "Frame/PerihelionFrameSubsystem.h"

#include "Frame/PerihelionBody.h"
#include "Frame/PerihelionBodyDefinition.h"
#include "Camera/PlayerCameraManager.h"
#include "Kismet/GameplayStatics.h"
#include "ProfilingDebugging/CsvProfiler.h"
#include "SimulationMath.h"

namespace
{
	// Leaving a sphere of influence takes a little more distance than entering it, so skimming the
	// boundary doesn't flip the frame back and forth.
	constexpr double LeaveMargin = 1.04;
	// Step used to differentiate the frame mapping when re-expressing a rider's velocity.
	constexpr double RebaseStep = 1.0 / 240.0;
}

TStatId UPerihelionFrameSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UPerihelionFrameSubsystem, STATGROUP_Tickables);
}

bool UPerihelionFrameSubsystem::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

void UPerihelionFrameSubsystem::RegisterBody(APerihelionBody* Body)
{
	if (Body && !Bodies.Contains(Body))
	{
		Bodies.Add(Body);
		bPosed = false;
	}
}

void UPerihelionFrameSubsystem::UnregisterBody(APerihelionBody* Body)
{
	Bodies.Remove(Body);
}

void UPerihelionFrameSubsystem::RegisterRider(UObject* Rider)
{
	if (Rider && Rider->Implements<UPerihelionFrameRider>())
	{
		Riders.AddUnique(Rider);
	}
}

void UPerihelionFrameSubsystem::UnregisterRider(UObject* Rider)
{
	Riders.Remove(Rider);
}

APerihelionBody* UPerihelionFrameSubsystem::FindBody(FName BodyId) const
{
	for (APerihelionBody* Body : Bodies)
	{
		if (Body && Body->BodyId() == BodyId)
		{
			return Body;
		}
	}
	return nullptr;
}

APerihelionBody* UPerihelionFrameSubsystem::GetStar() const
{
	for (APerihelionBody* Body : Bodies)
	{
		if (Body && Body->Definition && Body->Definition->bIsStar)
		{
			return Body;
		}
	}
	return nullptr;
}

FTransform UPerihelionFrameSubsystem::InertialPose(const APerihelionBody* Body, double AtTime) const
{
	if (!Body || !Body->Definition)
	{
		return FTransform::Identity;
	}
	const UPerihelionBodyDefinition& D = *Body->Definition;
	FVector Position = FVector::ZeroVector;
	if (D.OrbitRadiusM > 0.0)
	{
		PerihelionSim::Orbit Orbit;
		Orbit.radius = D.OrbitRadiusM;
		Orbit.period = D.OrbitPeriodS;
		Orbit.phase = D.OrbitPhaseRad;
		// Elliptical orbits use time since periapsis instead of the circular phase.
		Orbit.periTime = -D.OrbitPhaseRad * D.OrbitPeriodS / PerihelionSim::Tau;
		Orbit.eccentricity = D.OrbitEccentricity;
		Orbit.tilt = D.OrbitTiltRad;
		const PerihelionSim::Vec P = Orbit.Position(AtTime);
		// The shared maths is Y-up; Unreal is Z-up.
		Position = FVector(P.x, P.z, P.y) * 100.0;
		if (const APerihelionBody* Parent = FindBody(D.ParentId))
		{
			if (Parent != Body)
			{
				Position += InertialPose(Parent, AtTime).GetLocation();
			}
		}
	}
	FQuat Rotation = FQuat(FVector::ForwardVector, D.AxialTiltRad);
	if (D.SpinPeriodS > 0.0)
	{
		Rotation = Rotation * FQuat(FVector::UpVector, D.SpinPhaseRad + UE_DOUBLE_TWO_PI * AtTime / D.SpinPeriodS);
	}
	return FTransform(Rotation, Position);
}

FTransform UPerihelionFrameSubsystem::InertialToWorld(const APerihelionBody* InReference, double AtTime) const
{
	return InReference ? InertialPose(InReference, AtTime).Inverse() : FTransform::Identity;
}

void UPerihelionFrameSubsystem::ApplyPoses()
{
	const APerihelionBody* Ref = Reference.Get();
	const FTransform ToWorld = InertialToWorld(Ref, Time);
	for (APerihelionBody* Body : Bodies)
	{
		if (!Body)
		{
			continue;
		}
		if (Body == Ref)
		{
			// The reference rests at the origin. Only touch it if something displaced it.
			if (!Body->GetActorTransform().Equals(FTransform::Identity, 0.0))
			{
				Body->SetActorTransform(FTransform::Identity, false, nullptr, ETeleportType::TeleportPhysics);
			}
			continue;
		}
		Body->SetActorTransform(InertialPose(Body, Time) * ToWorld, false, nullptr, ETeleportType::TeleportPhysics);
	}
	// Evaluate after every transform, including the star, has been rebased.
	if (const APerihelionBody* Star = GetStar())
	{
		for (APerihelionBody* Body : Bodies)
		{
			if (Body && Body->Definition && (Body->Definition->bGlobeLighting || Body->Definition->RingMaterial))
			{
				Body->UpdateGlobeLight((Star->GetActorLocation() - Body->GetActorLocation()).GetSafeNormal());
			}
		}
	}
	bPosed = true;
	OnFrameUpdated.Broadcast();
}

FVector UPerihelionFrameSubsystem::PointVelocity(const APerihelionBody* Body, const FVector& LocalPointCm) const
{
	if (!Body || !Body->Definition)
	{
		return FVector::ZeroVector;
	}
	const APerihelionBody* Ref = Reference.Get();
	auto At = [&](const double AtTime)
	{
		return (InertialPose(Body, AtTime) * InertialToWorld(Ref, AtTime)).TransformPosition(LocalPointCm);
	};
	return (At(Time + RebaseStep) - At(Time)) / RebaseStep;
}

void UPerihelionFrameSubsystem::ChangeReference(APerihelionBody* NewReference)
{
	CSV_SCOPED_TIMING_STAT_GLOBAL(PlanetRebase);
	APerihelionBody* OldReference = Reference.Get();
	if (NewReference == OldReference)
	{
		return;
	}
	// old world -> inertial -> new world, now and one small step later (for velocities).
	auto Map = [&](double AtTime)
	{
		const FTransform OldWorldToInertial = OldReference ? InertialPose(OldReference, AtTime) : FTransform::Identity;
		return OldWorldToInertial * InertialToWorld(NewReference, AtTime);
	};
	const FTransform Now = Map(Time);
	const FTransform Soon = Map(Time + RebaseStep);
	for (const TWeakObjectPtr<UObject>& Weak : Riders)
	{
		UObject* Object = Weak.Get();
		IPerihelionFrameRider* Rider = Cast<IPerihelionFrameRider>(Object);
		const AActor* Actor = Cast<AActor>(Object);
		if (!Rider || !Actor)
		{
			continue;
		}
		const FVector P = Actor->GetActorLocation();
		const FVector V = Rider->GetFrameVelocity();
		const FVector NewVelocity = (Soon.TransformPosition(P + V * RebaseStep) - Now.TransformPosition(P)) / RebaseStep;
		Rider->RebaseToFrame(Now, NewVelocity);
	}
	Reference = NewReference;
	// Sky listeners run synchronously inside ApplyPoses. Do not select an atmosphere
	// by comparing the old view coordinates with the newly rebased planets.
	TGuardValue<FTransform> ViewGuard(ViewRebase, Now);
	ApplyPoses();
	UE_LOG(LogTemp, Log, TEXT("Perihelion frame: reference is now %s"), NewReference ? *NewReference->BodyId().ToString() : TEXT("open space"));
}

APerihelionBody* UPerihelionFrameSubsystem::DominantBody(const FVector& WorldPosition) const
{
	APerihelionBody* Best = nullptr;
	double BestRadius = TNumericLimits<double>::Max();
	for (APerihelionBody* Body : Bodies)
	{
		if (!Body || !Body->Definition || Body->Definition->bIsStar)
		{
			continue;
		}
		const double Influence = Body->InfluenceRadiusCm();
		if (Influence >= BestRadius || FVector::Dist(WorldPosition, Body->GetActorLocation()) >= Influence)
		{
			continue;
		}
		// A moon never claims space inside its parent's shell (ground + air): standing under the
		// moon must not hand you the moon's frame, gravity and sky.
		const APerihelionBody* Parent = FindBody(Body->Definition->ParentId);
		if (Parent && Parent->Definition && !Parent->Definition->bIsStar
			&& FVector::Dist(WorldPosition, Parent->GetActorLocation()) < Parent->ShellRadiusCm())
		{
			continue;
		}
		Best = Body;
		BestRadius = Influence;
	}
	return Best;
}

APerihelionBody* UPerihelionFrameSubsystem::NearestBody(const FVector& WorldPosition, const APerihelionBody* Keep) const
{
	APerihelionBody* Best = nullptr;
	double BestHeight = TNumericLimits<double>::Max();
	for (APerihelionBody* Body : Bodies)
	{
		if (!Body || !Body->Definition)
		{
			continue;
		}
		double Height = FMath::Max(FVector::Dist(WorldPosition, Body->GetActorLocation()) - Body->RadiusCm(), 0.0);
		if (Body == Keep)
		{
			Height *= 0.8;
		}
		if (Height < BestHeight)
		{
			Best = Body;
			BestHeight = Height;
		}
	}
	return Best;
}

double UPerihelionFrameSubsystem::HeightOverNearestBodyCm(const FVector& WorldPosition) const
{
	double Best = TNumericLimits<double>::Max();
	for (const APerihelionBody* Body : Bodies)
	{
		if (Body && Body->Definition)
		{
			Best = FMath::Min(Best, FVector::Dist(WorldPosition, Body->GetActorLocation()) - Body->RadiusCm());
		}
	}
	return Best;
}

APerihelionBody* UPerihelionFrameSubsystem::NearestWithAtmosphere(const FVector& WorldPosition) const
{
	APerihelionBody* Best = nullptr;
	double BestDistance = TNumericLimits<double>::Max();
	for (APerihelionBody* Body : Bodies)
	{
		if (!Body || !Body->Definition || Body->Definition->AtmosphereHeightM <= 0.0)
		{
			continue;
		}
		const double Distance = FVector::Dist(WorldPosition, Body->GetActorLocation()) - Body->RadiusCm();
		if (Distance < BestDistance)
		{
			Best = Body;
			BestDistance = Distance;
		}
	}
	return Best;
}

FVector UPerihelionFrameSubsystem::GravityAt(const FVector& WorldPosition) const
{
	const APerihelionBody* Body = DominantBody(WorldPosition);
	if (!Body)
	{
		const APerihelionBody* Star = GetStar();
		return Star ? Star->GravityAt(WorldPosition) : FVector::ZeroVector;
	}
	FVector Gravity = Body->GravityAt(WorldPosition);
	// Fields overlap just past a planet's shell: its moon's space still feels the planet, fading
	// out long before the moon's own ground, so there is no gravity cliff at the boundary.
	const APerihelionBody* Parent = FindBody(Body->Definition->ParentId);
	if (Parent && Parent->Definition && !Parent->Definition->bIsStar)
	{
		const double Shell = Parent->ShellRadiusCm();
		const double Weight = 1.0 - FMath::SmoothStep(Shell, Shell * 1.35, FVector::Dist(WorldPosition, Parent->GetActorLocation()));
		if (Weight > 0.0)
		{
			Gravity += Parent->GravityAt(WorldPosition) * Weight;
		}
	}
	return Gravity;
}

FVector UPerihelionFrameSubsystem::SpinVector() const
{
	const APerihelionBody* Ref = Reference.Get();
	if (!Ref || !Ref->Definition || Ref->Definition->SpinPeriodS <= 0.0)
	{
		return FVector::ZeroVector;
	}
	// In its own frame the reference's spin axis is its local +Z, which is world +Z.
	return FVector::UpVector * (UE_DOUBLE_TWO_PI / Ref->Definition->SpinPeriodS);
}

FVector UPerihelionFrameSubsystem::FictitiousAcceleration(const FVector& WorldPosition, const FVector& Velocity) const
{
	const FVector Omega = SpinVector();
	if (Omega.IsZero())
	{
		return FVector::ZeroVector;
	}
	const FVector R = WorldPosition;   // the reference sits at the origin
	return -2.0 * FVector::CrossProduct(Omega, Velocity) - FVector::CrossProduct(Omega, FVector::CrossProduct(Omega, R));
}

FQuat UPerihelionFrameSubsystem::SkyRotation() const
{
	return InertialToWorld(Reference.Get(), Time).GetRotation();
}

FVector UPerihelionFrameSubsystem::DirectionToStar(const FVector& From) const
{
	const APerihelionBody* Star = GetStar();
	return Star ? (Star->GetActorLocation() - From).GetSafeNormal(UE_SMALL_NUMBER, FVector::UpVector) : FVector::UpVector;
}

void UPerihelionFrameSubsystem::SetTime(double Seconds)
{
	// Riders stay where they are on the body they are at: remember each one's place in that
	// body's own space, move the rails, then put it back.
	struct FHeld { AActor* Actor; const APerihelionBody* Body; FTransform Local; };
	TArray<FHeld> Held;
	for (const TWeakObjectPtr<UObject>& Weak : Riders)
	{
		AActor* Actor = Cast<AActor>(Weak.Get());
		const APerihelionBody* Body = Actor ? DominantBody(Actor->GetActorLocation()) : nullptr;
		if (Body)
		{
			Held.Add({Actor, Body, Actor->GetActorTransform().GetRelativeTransform(Body->GetActorTransform())});
		}
	}
	Time = Seconds;
	ApplyPoses();
	for (const FHeld& Item : Held)
	{
		Item.Actor->SetActorTransform(Item.Local * Item.Body->GetActorTransform(), false, nullptr, ETeleportType::TeleportPhysics);
	}
}

void UPerihelionFrameSubsystem::Tick(float DeltaTime)
{
	Bodies.RemoveAll([](const TObjectPtr<APerihelionBody>& Body) { return !IsValid(Body); });
	if (Bodies.IsEmpty())
	{
		return;
	}
	Time += DeltaTime * TimeScale;
	if (!bPosed)
	{
		ApplyPoses();
	}
	if (const AActor* Watcher = Observer.Get())
	{
		const FVector At = Watcher->GetActorLocation();
		APerihelionBody* Current = Reference.Get();
		APerihelionBody* Wanted = DominantBody(At);
		// Out beyond every world's reach the frame stays with the world last left, not the star's.
		// In the star's frame every planet moves every tick, and moving a planet means moving its
		// hundreds of terrain pieces and everything standing on them: measured on the PC, that
		// took seconds a frame and the game looked frozen the moment you flew far enough out.
		if (!Wanted && Current)
		{
			Wanted = Current;
		}
		// Stay with the current reference until clearly outside it.
		if (Current && Wanted != Current && FVector::Dist(At, Current->GetActorLocation()) < Current->InfluenceRadiusCm() * LeaveMargin
			&& (!Wanted || Wanted->InfluenceRadiusCm() > Current->InfluenceRadiusCm()))
		{
			Wanted = Current;
		}
		const APlayerCameraManager* Camera = UGameplayStatics::GetPlayerCameraManager(this, 0);
		const double TanHalfFov = Camera ? FMath::Tan(FMath::DegreesToRadians(0.5 * Camera->GetFOVAngle())) : 1.0;
		if (Wanted != Current)
		{
			// Detach outgoing detail before moving the whole system, and attach
			// incoming detail only after its root has reached the new origin.
			for (APerihelionBody* Body : Bodies)
			{
				Body->UpdateTerrainView(FVector::Dist(At, Body->GetActorLocation()), TanHalfFov, true);
			}
			ChangeReference(Wanted);
			// A detached camera supplies its new pose on its next tick. Keep the
			// orbital surface visible until then, instead of creating all incoming
			// proxies during the same scene update as the outgoing removals.
			// Riders already have their rebased pose and must see full detail now.
			if (!Cast<IPerihelionFrameRider>(Watcher))
			{
				return;
			}
		}
		else
		{
			ApplyPoses();
		}
		const FVector Eye = Watcher->GetActorLocation();
		for (APerihelionBody* Body : Bodies)
		{
			Body->UpdateTerrainView(FVector::Dist(Eye, Body->GetActorLocation()), TanHalfFov);
		}
		return;
	}
	ApplyPoses();
}
