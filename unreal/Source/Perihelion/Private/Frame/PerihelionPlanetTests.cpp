#if WITH_DEV_AUTOMATION_TESTS

#include "Engine/StaticMesh.h"
#include "Frame/PerihelionBodyDefinition.h"
#include "Frame/PerihelionHeightField.h"
#include "Misc/AutomationTest.h"

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FPerihelionPlanetOceanTest, "Perihelion.Planet.Ocean",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FPerihelionPlanetOceanTest::RunTest(const FString& Parameters)
{
	UPerihelionBodyDefinition* Body = NewObject<UPerihelionBodyDefinition>();
	Body->OceanMesh = NewObject<UStaticMesh>(Body);
	TestFalse(TEXT("A dry world's underlay does not create an ocean"), Body->HasOcean());
	Body->Terrain.bContinents = true;
	TestTrue(TEXT("The same mesh slot supplies a wet world's ocean"), Body->HasOcean());
	Body->OceanMesh = nullptr;
	TestFalse(TEXT("A wet world without a sea mesh has no rendered ocean"), Body->HasOcean());
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FPerihelionPlanetHeightSeamTest, "Perihelion.Planet.HeightSeam",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FPerihelionPlanetHeightSeamTest::RunTest(const FString& Parameters)
{
	UPerihelionHeightField* Field = NewObject<UPerihelionHeightField>();
	constexpr int32 Resolution = 8;
	constexpr int32 Row = Resolution + 1;
	Field->Resolution = Resolution;
	Field->HighM = 65535.f;
	Field->Heights.Init(10000, 6 * Row * Row);
	// +Y uses X as its V axis. Raise the row one cell inside its border with +X.
	const int32 RaisedRow = (2 * Row + Resolution - 1) * Row;
	for (int32 I = 0; I < Row; ++I)
	{
		Field->Heights[RaisedRow + I] = 50000;
	}
	TestTrue(TEXT("The +X apron reads the raised +Y row"),
		FMath::IsNearlyEqual(Field->GridHeightM(0, Resolution + 1, Resolution / 2), 50000.0, 1e-6));
	TestTrue(TEXT("The shared edge keeps its original height"),
		FMath::IsNearlyEqual(Field->HeightM(FVector(1.0, 1.0, 0.0).GetSafeNormal()), 10000.0, 1e-4));
	const double Angle = UE_DOUBLE_PI / 4.0 - UE_DOUBLE_HALF_PI / (2.0 * Resolution);
	const FVector HalfCellInside = FVector(1.0, FMath::Tan(Angle), 0.0).GetSafeNormal();
	// At half a cell the fourth Catmull-Rom weight is -1/16, from the apron.
	TestTrue(TEXT("CPU interpolation uses the same apron as the GPU"),
		FMath::IsNearlyEqual(Field->HeightM(HalfCellInside), 7500.0, 1e-6));
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FPerihelionGeologyTest, "Perihelion.Planet.Geology",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FPerihelionGeologyTest::RunTest(const FString& Parameters)
{
	FPerihelionTerrainSettings Land;
	FPerihelionTerrainFeatureDef& Feature = Land.Features.AddDefaulted_GetRef();
	Feature.Direction = FVector::ForwardVector;
	Feature.Axis = FVector::RightVector;
	Feature.RadiusM = 100;
	Feature.HeightM = 50;
	const auto Sample = [&Land](double Y, double Z)
	{
		return FPerihelionTerrain::HeightM(Land, 1000, FVector(1, Y, Z).GetSafeNormal());
	};
	Feature.Type = EPerihelionTerrainFeature::ImpactBasin;
	TestTrue(TEXT("Impact excavates the centre"), Sample(0, 0) < -49);
	TestTrue(TEXT("Ejecta form a raised lip"), Sample(.1, 0) > 9);
	Feature.Type = EPerihelionTerrainFeature::Crater;
	TestTrue(TEXT("Legacy collision keeps its original floor"), FMath::Abs(Sample(0, 0)) < .01);
	Feature.Type = EPerihelionTerrainFeature::ShieldVolcano;
	TestTrue(TEXT("Caldera lies below summit rim"), Sample(0, 0) < Sample(.014, 0));
	TestTrue(TEXT("Shield returns to datum"), FMath::Abs(Sample(.2, 0)) < .01);
	Feature.Type = EPerihelionTerrainFeature::Rift;
	TestTrue(TEXT("Valley extends along strike"), Sample(.2, 0) < -20);
	TestTrue(TEXT("No fault on opposite hemisphere"), FPerihelionTerrain::HeightM(Land, 1000, -Feature.Direction) == 0);
	return true;
}

#endif
