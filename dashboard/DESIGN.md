# Dashboard design notes

**What it is.** A shared list for one fresher's off-campus job hunt, used by two people, mostly on
phones and often opened from an alert. Its job: show what arrived since you last looked, open the
real application page in one tap, and stop the two of you applying to the same job twice.

**Where the look comes from.** A student's desk: ruled notebook paper, a blue ballpoint, the red
margin line, and a yellow highlighter.

| Token | Hex | Used for |
| --- | --- | --- |
| Paper | `#F6F7F9` | page background (cool, not cream) |
| Sheet | `#FFFFFF` | the list and panels |
| Ink | `#1B2452` | all reading text (blue-black ballpoint) |
| Fresh ink | `#2440B8` | buttons, links, focus rings |
| Graphite | `#5E6577` | secondary text |
| Highlighter | `#FFF27A` | jobs you haven't seen, and nothing else |
| Margin | `#E58A99` | the margin rule; `#B42840` for warnings and closed jobs |
| Tick | `#1F7A50` | applied, healthy |

**Type.** Anek Latin (Ek Type, Mumbai), one variable family. Expanded width for the name of the
site, normal width for reading, condensed bold figures for the match score in the margin.

**Layout.** A notebook page: the left margin holds our judgement (the match score), the red rule
separates it from the posting. Phones get one column and the job opens over the list; wide screens
get navigation, list and job side by side. Everything is left aligned.

```
phone                                 wide screen
┌───────────────────────────┐         ┌──────────┬──────────────────┬──────────────────┐
│ Job hunt            Menu  │         │ Job hunt │ search  place    │ Machine Learning │
│ Checked 6 min ago.        │         │ checked  ├──┬───────────────┤ Engineer         │
│ New 12  Top 31  All  ...  │         │          │86│▓ML Engineer▓  │ Kaveri Labs      │
│ search      place  sort   │         │ New   12 │  │ Kaveri Labs   │ [Apply on        │
├──┬────────────────────────┤         │ Top   31 ├──┼───────────────┤  company site]   │
│86│▓Machine Learning Eng.▓ │         │ All  140 │84│ AI Engineer   │ Why it matches   │
│  │ Kaveri Labs   2 h ago  │         │ ...      │  │ Tessellate    │ Eligibility      │
│  │ Bengaluru, hybrid      │         │          │  │               │ Selection steps  │
│  │ [Apply on company site]│         │ Coverage │  │               │ Description      │
└──┴────────────────────────┘         └──────────┴──┴───────────────┴──────────────────┘
```

**Rules we hold to**
1. Yellow means you haven't seen it. Opening, applying or skipping clears it.
2. The real application page is one tap from every row, and the button says where it goes.
3. Our judgement sits in the margin; the posting sits on the lines.
4. The time of the last check is on every page, so you know the list is current.
5. No cards or shadows: rows on a sheet, rules between them.
6. One moment of motion: jobs that arrive while you're looking get highlighted with a swipe.

**Tried and dropped.** A handwriting face for the scores, like a teacher's marks: charming, but slower
to read and red marks read as failure. An indigo accent: too close to every SaaS dashboard, so the
blue is a ballpoint blue-black instead. Dot-separated meta lines: the time sits at the row's right
edge and the place gets its own line.
