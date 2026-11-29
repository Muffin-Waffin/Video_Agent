import React from "react";
import { Composition } from "remotion";
import { StoryRunner, StoryRunnerProps } from "../engine/loader/StoryRunner";
import { BridgeShort } from "./videos/bridge/Bridge";
import { StoryScene as WhyBlowingIntoGameCartridgesWasAMistake } from "./videos/why_blowing_into_game_cartridges_was_a_mistake/StoryScene";
import { StoryScene as TheGlitchThatSpawnedABillionDollarMechanic } from "./videos/the_glitch_that_spawned_a_billion_dollar_mechanic/StoryScene";
import { Scene2D as WhyEarlyVideoGameGraphicsForcedDevelopersToInventFakePhysics } from "./videos/why_early_video_game_graphics_forced_developers_to_invent_fake_physics/Scene2D";
import { Scene2D as TheWoodenMatrixHowCardboardAndPulleysInventedVr } from "./videos/the_wooden_matrix_how_cardboard_and_pulleys_invented_vr/Scene2D";
import { Scene2D as WhenPlasticCartridgesBecameLethalWeapons } from "./videos/when_plastic_cartridges_became_lethal_weapons/Scene2D";
import { Scene2D as HowAFakeVirtualEconomySurvivedHyperinflation } from "./videos/how_a_fake_virtual_economy_survived_hyperinflation/Scene2D";
import { BridgeShort as SkillTheInfiniteLobby } from "./videos/skill_the_infinite_lobby/Bridge";
import { BridgeShort as SkillTheInfiniteLoadingScreen } from "./videos/skill_the_infinite_loading_screen/Bridge";
import { BridgeShort as SkillTheFinalBoss } from "./videos/skill_the_final_boss/Bridge";
import { BridgeShort as TheGlitchThatSpawnedAnEntireVirtualEcosystem } from "./videos/the_glitch_that_spawned_an_entire_virtual_ecosystem/Bridge";
import { BridgeShort as TheGlitchThatAccidentallyInventedOpenWorldGaming } from "./videos/the_glitch_that_accidentally_invented_open_world_gaming/Bridge";
import { BridgeShort as TheGlitchThatSpawnedABillionDollarEmpire } from "./videos/the_glitch_that_spawned_a_billion_dollar_empire/Bridge";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="StoryComposition"
        component={StoryRunner as unknown as React.FC<Record<string, unknown>>}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          storyId: "default",
          title: "Generated Story",
          shots: [],
        } satisfies StoryRunnerProps}
      />
      <Composition
        id="BridgeShort"
        component={BridgeShort}
        durationInFrames={2010}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-glitch-that-spawned-a-billion-dollar-empire"
        component={TheGlitchThatSpawnedABillionDollarEmpire}
        durationInFrames={2010}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-glitch-that-accidentally-invented-open-world-gaming"
        component={TheGlitchThatAccidentallyInventedOpenWorldGaming}
        durationInFrames={2010}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-glitch-that-spawned-an-entire-virtual-ecosystem"
        component={TheGlitchThatSpawnedAnEntireVirtualEcosystem}
        durationInFrames={2010}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="skill-the-final-boss"
        component={SkillTheFinalBoss}
        durationInFrames={1800}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="skill-the-infinite-loading-screen"
        component={SkillTheInfiniteLoadingScreen}
        durationInFrames={1839}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="skill-the-infinite-lobby"
        component={SkillTheInfiniteLobby}
        durationInFrames={1419}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="how-a-fake-virtual-economy-survived-hyperinflation"
        component={HowAFakeVirtualEconomySurvivedHyperinflation}
        durationInFrames={1557}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="when-plastic-cartridges-became-lethal-weapons"
        component={WhenPlasticCartridgesBecameLethalWeapons}
        durationInFrames={633}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-wooden-matrix-how-cardboard-and-pulleys-invented-vr"
        component={TheWoodenMatrixHowCardboardAndPulleysInventedVr}
        durationInFrames={1571}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="why-early-video-game-graphics-forced-developers-to-invent-fake-physics"
        component={WhyEarlyVideoGameGraphicsForcedDevelopersToInventFakePhysics}
        durationInFrames={1859}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-glitch-that-spawned-a-billion-dollar-mechanic"
        component={TheGlitchThatSpawnedABillionDollarMechanic}
        durationInFrames={1529}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="why-blowing-into-game-cartridges-was-a-mistake"
        component={WhyBlowingIntoGameCartridgesWasAMistake}
        durationInFrames={2136}
        fps={30}
        width={1080}
        height={1920}
      />
    </>
  );
};
