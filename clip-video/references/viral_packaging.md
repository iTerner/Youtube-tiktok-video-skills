# Viral Packaging (TikTok & YouTube Shorts)

Copy cannot save a weak clip. YouTube ranks a Short by three things: does the viewer stay or swipe, how much of it do they watch, and do they like it ([YouTube Help](https://support.google.com/youtube/answer/11914225)). TikTok gives the most weight to watch time, and it reads the caption, the hashtags and the sound to find the first viewers. So each text has one job:

| Text | Job | Where the viewer sees it |
| --- | --- | --- |
| Hook title | Stop the swipe | On the video, first 5 s, often without sound |
| Captions | Hold the viewer | On the video, all the time |
| Cover words | Win the tap on the profile | Profile grid, about 200 px wide |
| TikTok caption | Get the right first viewers, start comments | Below the video, and in search |
| YouTube title | Get the right first viewers, name the moment | Below the video, and in search |
| YouTube description | Search, credit | Search only |
| Pinned comment | Start the first replies | Top of the comments |

**One fact per text.** The viewer reads the hook, the title and the caption in the same second. If two of them say the same thing, one is wasted.

## 1. Before you write: the three answers

Watch the clip and write these down. All copy comes from them.

1. **Emotion you can see:** what do the face and the voice do? (cries with laughter, goes silent, screams at a screen)
2. **Specific cause:** the strangest true detail, with a name or a number. (an AI manager named Hank, $0.17 left, 46 agents)
3. **Open question:** what does the viewer not know at second 3?

If answer 2 fits any other clip, you have not found the detail yet. If there is no answer 3, the clip starts too late or shows the end too early.

## 2. Hook title (`--hook-title`)

- 5–10 words, at most 60 characters, 1 emoji at the end.
- Say the cause and hold back the result. Never write the payoff.
- Do not repeat the first spoken line. The sound is off for many viewers: give the context that they miss.
- Put the one absurd word in `*stars*`.
- A stranger must understand it. Explain the role, not the name, when the name is not famous: "his AI manager", not "Hank".

| Weak | Strong | Why |
| --- | --- | --- |
| `xQc tried AI and immediately lost it 😭` | `his AI manager just called *HR* on him 💀` | Names the event |
| `Wait until you see what happens 🤯` | `he asked for a mouse. it built *THIS* 😭` | The gap is about this clip |

## 3. YouTube title (`youtube_title`, `youtube_title_alt`)

- At most 45 characters. The limit is 100, but the feed cuts the rest.
- Pattern of the xQc clips with the most views: **name + visible emotion + "after / because" + specific cause**. Example: "xQc dies laughing after his AI screams for no reason" (31 s, 912 K views).
- Streamer name first. It is the search word and the reason to stop.
- At most 1 emoji, no hashtag, no ALL-CAPS sentence. One word in caps is fine.
- `youtube_title_alt` uses another angle on the same moment, not other words for the same angle. Use it when "viewed" is below the usual level of the channel after 24 hours.

## 4. TikTok caption (`tiktok_caption`)

Ready to paste: text first, hashtags last.

- At most 30 words of text.
- Sentence 1: the moment in the words that a person types in search: streamer + game or tool + what happens.
- Sentence 2: a question that only this clip can get, with two sides or a quick answer. "Would you work for Hank or quit on day one?"
- 3–5 hashtags. TikTok accepts 5 at most: streamer, topic, tool or game, community.

## 5. YouTube description (`youtube_description`)

- Sentence 1: what happens, with the full names of the streamer, the game and the tools. Do not give away the end.
- Sentence 2: credit. "Clip from xQc's stream, full video on his channel."
- Last line: 3–5 hashtags with `#shorts`. YouTube shows at most three of them at the title.
- Do not repeat the TikTok caption.

## 6. Pinned comment (`pinned_comment`)

- The channel posts it in the first minute and pins it.
- Take a side in one short sentence, then ask. People reply to correct an opinion.
- Another question than in the caption.

## 7. Cover words (`--cover-words`)

- 1–3 words, large. The subject, not the reaction: `AI HR`, `$0.17 LEFT`.

## 8. What does not go in

- **Hype words:** insane, crazy, epic, gone wrong, wait for it, you won't believe. They promise and do not say what happens.
- **Questions that fit every clip:** "Thoughts?", "Agree?", "What do you think?".
- **Requests for engagement:** "like if", "tag a friend", "comment YES", "follow for more". TikTok forbids content that tricks its recommendation system. Followers come from clips of the same kind, posted often.
- **Spam hashtags:** `#fyp`, `#viral`, `#trending`. They name no topic and use one of five places.
- **Untrue drama.** The viewer leaves, and YouTube removes misleading hashtags and metadata.
- **The same sentence in many clips.** YouTube checks channels for mass-produced content. Each clip of a batch needs another sentence form, another question and another emoji.

## 9. The check

`finish-keep` runs `tools/copycheck.py`:

- **Stops the export:** a missing field, more than 5 hashtags in the TikTok caption, a YouTube title over 100 characters, a swear.
- **Prints `viral copy warning`:** each other rule that a program can test. Correct every warning, or write the reason in `WORK/notes.txt`.

Then read all copy of the batch in one go, as a stranger: would you stop for this one?

## COPY.json

```json
{
  "tiktok_caption": "xQc built an office full of AI workers and one of them reported him to HR. Would you work for Hank or quit on day one? #xqc #ai #vibecoding #gamedev",
  "youtube_title": "xQc gets reported to HR by his own AI 💀",
  "youtube_title_alt": "xQc's AI employee has had enough of him",
  "youtube_description": "xQc walks through the office game that his AI agents made, and one AI employee calls human resources on him. Clip from xQc's stream, full video on his channel.\n#shorts #xqc #ai #vibecoding",
  "pinned_comment": "The AI was right to report him. Whose side are you on?",
  "hashtags": "#xqc #ai #vibecoding #gamedev #shorts",
  "why": "He annoys an AI worker, it says it calls HR, he laughs. A stranger gets it without the stream."
}
```
