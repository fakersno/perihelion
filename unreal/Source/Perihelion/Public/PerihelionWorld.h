#pragma once
#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "PerihelionData.h"
#include "SimulationMath.h"
#include "PerihelionWorld.generated.h"

class ACelestialBody;
class APerihelionCharacter;
class APerihelionShip;
class UPerihelionGameInstance;
class UPerihelionHUD;
class UTextureRenderTarget2D;
class USceneCaptureComponent2D;
class UPointLightComponent;
class UAudioComponent;
class UMaterialParameterCollection;
class UPostProcessComponent;
class UStaticMesh;
class UStaticMeshComponent;

UCLASS(Blueprintable)
class PERIHELION_API APerihelionWorld : public AActor
{
    GENERATED_BODY()
public:
    APerihelionWorld();
    virtual void BeginPlay() override;
    virtual void Tick(float DeltaSeconds) override;
    ACelestialBody* DominantBody(FVector Point) const;
    FVector GravityAt(FVector Point) const;
    double DilationAt(FVector Point) const;
    void PlacePlayer();
    void ResetLoop();
    void Die(const FString& Reason);
    void Interact();
    void OpenLog();
    void OpenMap();
    void TogglePause();
    void Photograph();
    void ToggleAntennae();
    bool Observed(FVector Point,double Range=16000) const;
    FString FocusPrompt() const;
    void Choose(int32 Index);
    UPROPERTY() TObjectPtr<APerihelionCharacter> Player;
    UPROPERTY() TObjectPtr<APerihelionShip> Ship;
    UPROPERTY() TObjectPtr<UPerihelionHUD> HUD;
    UPROPERTY() TObjectPtr<UPerihelionGameInstance> State;
    UPROPERTY() TMap<FString,TObjectPtr<ACelestialBody>> Bodies;
    UPROPERTY() TMap<FString,TObjectPtr<USceneComponent>> Groups;
    UPROPERTY() TObjectPtr<UTextureRenderTarget2D> PhotoTarget;
    UPROPERTY() TObjectPtr<USceneCaptureComponent2D> PhotoCapture;
    UPROPERTY() TObjectPtr<UPointLightComponent> StarLight;
    UPROPERTY() TObjectPtr<UStaticMeshComponent> Starfield;
    UPROPERTY() TObjectPtr<UAudioComponent> Music;
    UPROPERTY() TMap<FString,TObjectPtr<UAudioComponent>> SignalAudio;
    UPROPERTY() TObjectPtr<UPostProcessComponent> Post;
    UPROPERTY() TObjectPtr<UMaterialParameterCollection> WorldParameters;
    PerihelionSim::Clocks Clocks;
    bool bFrozen=false,bEnding=false,bPhotoVisible=false;
    bool bAntennae=false;
    FString PanelMode;
private:
    PerihelionData::Object WorldData,AssetData;
    TMap<FString,PerihelionData::Object> GroupData;
    TMap<FString,FTransform> RestTransforms;
    TMap<UPrimitiveComponent*,PerihelionData::Object> InteractionData;
    TMap<FString,double> Timers;
    TMap<FString,int32> QuantumAt;
    TSet<FString> HiddenGroups;
    TArray<FString> ChoiceTargets;
    FString DialogueId,CurrentTrack;
    FTransform PhotoPose;
    double PhotoFov=80,DeathDelay=0,EndingTime=0,DeepTime=0;
    bool bDying=false,bEvensong=false;
    void Build();
    void Step(double Delta);
    void UpdateStory(double Delta);
    void UpdateQuantum(double Delta);
    void UpdateAudio();
    void OpenDialogue(const FString& Id);
    void DialogueNode(const FString& Id);
    void ReadText(const FString& Id);
    void SetPanel(const FString& Mode,const FString& Title,const FString& Body,const TArray<FString>& Choices,bool Freeze);
    void ClosePanel();
    void SetGroupVisible(const FString& Id,bool Visible);
    PerihelionData::Object Focused() const;
    void Use(const PerihelionData::Object& Interaction);
    UStaticMesh* Mesh(const FString& Id) const;
};
