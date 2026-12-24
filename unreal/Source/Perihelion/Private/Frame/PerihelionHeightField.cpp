#include "Frame/PerihelionHeightField.h"

namespace
{
	// The same six faces as PerihelionPlanetBuilder.cpp: normal, then the two edge directions.
	const FVector FaceAxes[6][3] = {
		{{1, 0, 0}, {0, 1, 0}, {0, 0, 1}}, {{-1, 0, 0}, {0, 0, 1}, {0, 1, 0}},
		{{0, 1, 0}, {0, 0, 1}, {1, 0, 0}}, {{0, -1, 0}, {1, 0, 0}, {0, 0, 1}},
		{{0, 0, 1}, {1, 0, 0}, {0, 1, 0}}, {{0, 0, -1}, {0, 1, 0}, {1, 0, 0}},
	};
}

void UPerihelionHeightField::Spot(const FVector& D, int32& Face, int32& I, int32& J, double& Fu, double& Fv) const
{
	const double Ax = FMath::Abs(D.X), Ay = FMath::Abs(D.Y), Az = FMath::Abs(D.Z);
	if (Ax >= Ay && Ax >= Az)
	{
		Face = D.X > 0.0 ? 0 : 1;
	}
	else if (Ay >= Az)
	{
		Face = D.Y > 0.0 ? 2 : 3;
	}
	else
	{
		Face = D.Z > 0.0 ? 4 : 5;
	}
	const double Along = FVector::DotProduct(D, FaceAxes[Face][0]);
	// The grid is even in the angle across the face (the tangent warp), not in the flat coordinate.
	const double U = FMath::Atan(FVector::DotProduct(D, FaceAxes[Face][1]) / Along) / (UE_DOUBLE_PI / 4.0);
	const double V = FMath::Atan(FVector::DotProduct(D, FaceAxes[Face][2]) / Along) / (UE_DOUBLE_PI / 4.0);
	const double Gu = FMath::Clamp((U + 1.0) * 0.5 * Resolution, 0.0, Resolution - 1e-9);
	const double Gv = FMath::Clamp((V + 1.0) * 0.5 * Resolution, 0.0, Resolution - 1e-9);
	I = static_cast<int32>(Gu);
	J = static_cast<int32>(Gv);
	Fu = Gu - I;
	Fv = Gv - J;
}

UPerihelionHeightField::FCorner UPerihelionHeightField::Locate(const FVector& D) const
{
	int32 Face, I, J;
	double Fu, Fv;
	Spot(D, Face, I, J, Fu, Fv);
	const int32 Row = Resolution + 1;
	const int32 Base = (Face * Row + J) * Row + I;
	FCorner Corner;
	Corner.Index[0] = Base;
	Corner.Index[1] = Base + 1;
	Corner.Index[2] = Base + Row;
	Corner.Index[3] = Base + Row + 1;
	Corner.Weight[0] = (1.0 - Fu) * (1.0 - Fv);
	Corner.Weight[1] = Fu * (1.0 - Fv);
	Corner.Weight[2] = (1.0 - Fu) * Fv;
	Corner.Weight[3] = Fu * Fv;
	return Corner;
}

double UPerihelionHeightField::HeightM(const FVector& UnitDirection) const
{
	int32 Face, I, J;
	double Fu, Fv;
	Spot(UnitDirection, Face, I, J, Fu, Fv);
	return LowM + (HighM - LowM) * Interpolate(Face, I, J, Fu, Fv, true) / 65535.0;
}

double UPerihelionHeightField::TriangleHeightM(const FVector& UnitDirection, double RadiusM) const
{
	int32 Face, I, J;
	double Fu, Fv;
	Spot(UnitDirection, Face, I, J, Fu, Fv);
	const FVector* Axes = FaceAxes[Face];
	const double Step = UE_DOUBLE_HALF_PI / Resolution;
	const double Left = FMath::Tan(I * Step - UE_DOUBLE_PI * .25);
	const double Bottom = FMath::Tan(J * Step - UE_DOUBLE_PI * .25);
	const double Right = FMath::Tan((I + 1) * Step - UE_DOUBLE_PI * .25);
	const double Top = FMath::Tan((J + 1) * Step - UE_DOUBLE_PI * .25);
	const double Depth = FVector::DotProduct(UnitDirection, Axes[0]);
	const double U = (FVector::DotProduct(UnitDirection, Axes[1]) / Depth - Left) / (Right - Left);
	const double V = (FVector::DotProduct(UnitDirection, Axes[2]) / Depth - Bottom) / (Top - Bottom);
	// AddQuad splits from (0,0) to (1,1). In cube-face projection reciprocal
	// depth is affine inside each triangle, even on very steep cliffs.
	auto InverseDepth = [&](int32 X, int32 Y, double A, double B)
	{
		return FMath::Sqrt(1. + A*A + B*B) / (RadiusM + GridHeightM(Face, X, Y));
	};
	const double Edge = U > V ? InverseDepth(I+1, J, Right, Bottom) : InverseDepth(I, J+1, Left, Top);
	const double Inverse = (1.-FMath::Max(U,V)) * InverseDepth(I, J, Left, Bottom)
		+ FMath::Abs(U-V) * Edge + FMath::Min(U,V) * InverseDepth(I+1, J+1, Right, Top);
	return 1. / (Inverse * Depth) - RadiusM;
}

double UPerihelionHeightField::GridHeightM(const int32 Face, const int32 I, const int32 J) const
{
	return LowM + (HighM - LowM) * GridSample(Face, I, J) / 65535.0;
}

double UPerihelionHeightField::GridSample(const int32 Face, const int32 I, const int32 J) const
{
	const int32 Row = Resolution + 1;
	if (I >= 0 && I <= Resolution && J >= 0 && J <= Resolution)
	{
		return Heights[(Face * Row + J) * Row + I];
	}

	const double Step = UE_DOUBLE_HALF_PI / Resolution;
	const FVector* Axes = FaceAxes[Face];
	const FVector Direction = (Axes[0] + FMath::Tan(I * Step - UE_DOUBLE_PI / 4.0) * Axes[1]
		+ FMath::Tan(J * Step - UE_DOUBLE_PI / 4.0) * Axes[2]).GetSafeNormal();
	int32 OtherFace, OtherI, OtherJ;
	double Fu, Fv;
	Spot(Direction, OtherFace, OtherI, OtherJ, Fu, Fv);
	// Construct the apron from the stored field with clamped samples. This avoids recursively sampling aprons.
	return Interpolate(OtherFace, OtherI, OtherJ, Fu, Fv, false);
}

double UPerihelionHeightField::Interpolate(const int32 Face, const int32 I, const int32 J, const double Fu, const double Fv, const bool bUseApron) const
{
	auto Weights = [](const double F, double W[4])
	{
		W[0] = F * (-0.5 + F * (1.0 - 0.5 * F));
		W[1] = 1.0 + F * F * (-2.5 + 1.5 * F);
		W[2] = F * (0.5 + F * (2.0 - 1.5 * F));
		W[3] = F * F * (-0.5 + 0.5 * F);
	};
	double Wu[4], Wv[4];
	Weights(Fu, Wu);
	Weights(Fv, Wv);
	const int32 Row = Resolution + 1;
	const int32 First = Face * Row * Row;
	const bool bAtEdge = bUseApron && (I == 0 || I == Resolution - 1 || J == 0 || J == Resolution - 1);
	double Level = 0.0;
	for (int32 B = 0; B < 4; ++B)
	{
		const int32 Y = FMath::Clamp(J - 1 + B, 0, Resolution);
		for (int32 A = 0; A < 4; ++A)
		{
			const int32 X = FMath::Clamp(I - 1 + A, 0, Resolution);
			const double Sample = bAtEdge ? GridSample(Face, I - 1 + A, J - 1 + B) : Heights[First + Y * Row + X];
			Level += Sample * (Wu[A] * Wv[B]);
		}
	}
	return Level;
}

double UPerihelionHeightField::Sample(const TArray<uint8>& Map, const FVector& UnitDirection) const
{
	if (Map.Num() != Heights.Num())
	{
		return 0.0;
	}
	const FCorner C = Locate(UnitDirection);
	double Value = 0.0;
	for (int32 K = 0; K < 4; ++K)
	{
		Value += Map[C.Index[K]] * C.Weight[K];
	}
	return Value / 255.0;
}
