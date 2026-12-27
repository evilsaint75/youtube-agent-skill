import json, shutil, time
from pathlib import Path
from youtube_agent.scene_planner import plan_script_scenes
from youtube_agent.local_providers import LocalNarrator
from youtube_agent.local_media import transcribe_audio, DEFAULT_WHISPER_MODEL
from youtube_agent.scene_alignment import align_scene_plan_to_srt
from youtube_agent.scene_asset_qa import inspect_scene_assets
from youtube_agent.scene_review import create_scene_review_sheet

ROOT=Path(r"C:\Users\markg\Developer\youtube-agent-skill")
OUT=Path(r"C:\Users\markg\AppData\Local\Temp\agent3-live-demo")
(OUT/"assets").mkdir(parents=True,exist_ok=True)
IMAGE=ROOT/"docs"/"assets"/"agent3-local-scene-demo.png"
shutil.copy2(IMAGE,OUT/"assets"/"scene_001.png")
def show(text):
    print(text,flush=True); time.sleep(2.2)
show("YOUTUBE AGENT 3.0 | LIVE LOCAL WORKFLOW")
show("Environment: Windows PC | Python | local-only providers")
script="YouTube Agent 3.0 turns a creator script into a structured scene plan. Local narration is generated offline. Whisper creates subtitles from the audio. Scene timing is aligned approximately to the transcript. Each visual is checked for technical integrity and placed in a local human review sheet."
plan=plan_script_scenes(script,title="Agent 3.0 live workflow demo",aspect_ratio="16:9",target_scene_seconds=8,words_per_minute=150)
plan["scenes"]=plan["scenes"][:1]
scene=plan["scenes"][0]
scene["image"]="assets/scene_001.png"
scene["asset_status"]="operator_supplied_demo_asset"
scene["source_note"]="Previously generated local smoke-test image; rights not confirmed; review required."
plan["_manifest_dir"]=str(OUT)
(OUT/"project.json").write_text(json.dumps(plan,indent=2),encoding="utf-8")
show(f"[1/5] SCRIPT PLANNER  |  scenes={len(plan['scenes'])}  |  estimated={plan['planning']['estimated_runtime_seconds']}s")
narration=scene["narration_text"]
audio=OUT/"narration.wav"
tts=LocalNarrator().synthesize(narration,str(audio),speed=175)
show(f"[2/5] OFFLINE NARRATION  |  provider={tts.get('provider','windows-speech-local')}  |  cost=0")
srt=OUT/"captions.srt"
tx=transcribe_audio(str(audio),str(srt),str(DEFAULT_WHISPER_MODEL),"en")
show(f"[3/5] WHISPER TRANSCRIPTION  |  provider={tx['provider']}  |  subtitles={srt.exists()}")
aligned=align_scene_plan_to_srt(plan,srt)
(OUT/"aligned-plan.json").write_text(json.dumps(aligned,indent=2),encoding="utf-8")
show("[4/5] NARRATION ALIGNMENT  |  approximate word-progress timing  |  operator review required")
qa=inspect_scene_assets(plan)
show(f"[5/5] SCENE ASSET QA  |  passed={qa['passed']}  |  scenes={len(qa['scenes'])}")
sheet=create_scene_review_sheet(OUT/"project.json","scene-review.html")
show(f"LOCAL REVIEW SHEET  |  {sheet['output']}  |  images={sheet['images_found']}  |  approval={sheet['approval_granted']}")
show("DEMO COMPLETE | local-only | no hosted fallback | rights remain unconfirmed")
print("Output folder:",OUT,flush=True)
time.sleep(3)
