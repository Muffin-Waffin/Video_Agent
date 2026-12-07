import React from "react";
import { Composition } from "remotion";
import { StoryRunner, StoryRunnerProps } from "../engine/loader/StoryRunner";
import { BridgeShort } from "./videos/bridge/Bridge";
import { FullVideo as TheWorstMarathonEver34e84ce9Full } from "./videos/the_worst_marathon_ever_34e84ce9/FullVideo";
import { SingleShotScene as TheWorstMarathonEver34e84ce9Shot03 } from "./videos/the_worst_marathon_ever_34e84ce9/shots/shot_03";
import { SingleShotScene as TheWorstMarathonEver34e84ce9Shot02 } from "./videos/the_worst_marathon_ever_34e84ce9/shots/shot_02";
import { SingleShotScene as TheWorstMarathonEver34e84ce9Shot01 } from "./videos/the_worst_marathon_ever_34e84ce9/shots/shot_01";
import { SingleShotScene as TheMostCursedMarathon22a06ec0Shot01 } from "./videos/the_most_cursed_marathon_22a06ec0/shots/shot_01";
import { SingleShotScene as TheRoundHoleSecret22d9e87bShot01 } from "./videos/the_round_hole_secret_22d9e87b/shots/shot_01";
import { FullVideo as TheRoundHoleTruth7d50ebe3Full } from "./videos/the_round_hole_truth_7d50ebe3/FullVideo";
import { SingleShotScene as TheRoundHoleTruth7d50ebe3Shot04 } from "./videos/the_round_hole_truth_7d50ebe3/shots/shot_04";
import { SingleShotScene as TheRoundHoleTruth7d50ebe3Shot03 } from "./videos/the_round_hole_truth_7d50ebe3/shots/shot_03";
import { SingleShotScene as TheRoundHoleTruth7d50ebe3Shot02 } from "./videos/the_round_hole_truth_7d50ebe3/shots/shot_02";
import { SingleShotScene as TheRoundHoleTruth7d50ebe3Shot01 } from "./videos/the_round_hole_truth_7d50ebe3/shots/shot_01";
import { FullVideo as TheRoundHoleTrap29fc7705Full } from "./videos/the_round_hole_trap_29fc7705/FullVideo";
import { SingleShotScene as TheRoundHoleTrap29fc7705Shot02 } from "./videos/the_round_hole_trap_29fc7705/shots/shot_02";
import { SingleShotScene as TheRoundHoleTrap29fc7705Shot01 } from "./videos/the_round_hole_trap_29fc7705/shots/shot_01";
import { SingleShotScene as TheGreatSodaGeyserShot01 } from "./videos/the_great_soda_geyser/shots/shot_01";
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
        id="the-great-soda-geyser-shot-01"
        component={TheGreatSodaGeyserShot01}
        durationInFrames={113}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-round-hole-trap-29fc7705-shot-01"
        component={TheRoundHoleTrap29fc7705Shot01}
        durationInFrames={190}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-round-hole-trap-29fc7705-shot-02"
        component={TheRoundHoleTrap29fc7705Shot02}
        durationInFrames={152}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-round-hole-trap-29fc7705-full"
        component={TheRoundHoleTrap29fc7705Full}
        durationInFrames={342}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-round-hole-truth-7d50ebe3-shot-01"
        component={TheRoundHoleTruth7d50ebe3Shot01}
        durationInFrames={103}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-round-hole-truth-7d50ebe3-shot-02"
        component={TheRoundHoleTruth7d50ebe3Shot02}
        durationInFrames={223}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-round-hole-truth-7d50ebe3-shot-03"
        component={TheRoundHoleTruth7d50ebe3Shot03}
        durationInFrames={145}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-round-hole-truth-7d50ebe3-shot-04"
        component={TheRoundHoleTruth7d50ebe3Shot04}
        durationInFrames={153}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-round-hole-truth-7d50ebe3-full"
        component={TheRoundHoleTruth7d50ebe3Full}
        durationInFrames={624}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-round-hole-secret-22d9e87b-shot-01"
        component={TheRoundHoleSecret22d9e87bShot01}
        durationInFrames={166}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-most-cursed-marathon-22a06ec0-shot-01"
        component={TheMostCursedMarathon22a06ec0Shot01}
        durationInFrames={190}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-worst-marathon-ever-34e84ce9-shot-01"
        component={TheWorstMarathonEver34e84ce9Shot01}
        durationInFrames={141}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-worst-marathon-ever-34e84ce9-shot-02"
        component={TheWorstMarathonEver34e84ce9Shot02}
        durationInFrames={209}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-worst-marathon-ever-34e84ce9-shot-03"
        component={TheWorstMarathonEver34e84ce9Shot03}
        durationInFrames={258}
        fps={30}
        width={1080}
        height={1920}
      />
      <Composition
        id="the-worst-marathon-ever-34e84ce9-full"
        component={TheWorstMarathonEver34e84ce9Full}
        durationInFrames={608}
        fps={30}
        width={1080}
        height={1920}
      />
    </>
  );
};
