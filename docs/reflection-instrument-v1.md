# Threadline: reflection instrument (v1)

> Companion to `architecture-v3.md`. This is a question bank, not a mandatory questionnaire. The questions, answer scales and frequencies are design recommendations, not validated measurement instruments. Fixed questions are versioned: changing a question's wording creates a new question ID, so trends never break silently.

## Principles

- **Comparison vs. tuning.** The daily set and the next-morning explain-back run on every workday, including days without Threadline. Only these measures can show whether Threadline works. Block checkpoints exist only on Threadline days and are used for tuning (block length, friction, growth-mode selectivity).
- **Predict, then test.** People rate their understanding too high right after working, because the material still feels fluent. So the block checkpoint asks for a *prediction*, and a delayed explain-back tests it. The gap between the two is a measure in its own right.
- **Ask about switching when it happens.** Reasons given at the end of a block are reconstructed after the fact. One-tap questions at the moment of switching are more accurate and lighter.
- **Ask about experience in the moment, not afterwards.** End-of-day ratings are dominated by the best or worst moment and by how the day ended. Block-level ratings track what actually happened.
- **One question per construct.** A single question holds up reasonably well for broad constructs like enjoyment and meaning, and longer scales aren't worth the burden.
- **Don't ask what the logs already show.** See "Logged signals" below.
- **Preserve raw answers.** Text and voice-transcript answers are stored as facts. Any LLM interpretation is a separate event.
- **Skips are allowed and logged.** A rising skip rate means the instrument is too heavy.
- **Show trends weekly, never live**, so you aren't scoring yourself during the day.
- **At most one dynamic follow-up per reflection.**

## Block checkpoint

Deep and development blocks only, 1–2 minutes. Batch blocks get only question 5, and only when something is unfinished.

1. **How well did you maintain intellectual continuity during this block?**
   Completely fragmented · Frequently distracted · Some unnecessary context switching · Mostly sustained concentration · Deep, uninterrupted intellectual engagement
2. **How does your mind feel after this block?**
   Depleted (I struggle to think clearly) · Fatigued (thinking requires noticeable effort) · Neutral (neither energized nor exhausted) · Engaged (I still have intellectual energy) · Invigorated (I feel eager to think and learn more)
3. **Three days from now, without notes, how well will you be able to explain this work?** This is a prediction, compared later with the delayed explain-back.
   I'd need AI to explain it again · I'd recognize the concepts when presented · I could explain the main ideas independently · I could defend the decisions and their trade-offs · I could apply these principles to a different problem
4. **One context-specific exercise**, generated from the actual work. Voice or text, skippable. Examples:
   - Why did you choose this architecture over the alternative?
   - What assumptions does your proposed methodology depend on?
   - What trade-offs did you identify independently?
   - What question should you ask the agent next, and why?
   - What broader principle can you extract from the problem you just solved?
5. **Asked only if the work is unfinished: Where should you resume, and what's still unclear?** One line.

## In the moment

Sampled, one tap, a few times a day at most.

- **When you confirm a switch out of a deep block:** "What's pulling you?"
  Fear of falling behind · Agent finished · Curiosity · Remembered something · Genuinely needed · Habit · Other
  Occasional follow-up: "What did you believe would happen if you didn't switch?"
- **When you reveal the answer before reasoning in growth mode:** "Why efficient this time?"
  No time · Not valuable here · Already know this · Other
- **When you reject a recommendation:** "What did Threadline miss?" Optional text.

## Daily

End of day, every workday including days without Threadline, 2–3 minutes.

1. **How much did you enjoy your work today?**
   Strongly disliked it · Found it somewhat unenjoyable · Felt neutral · Genuinely enjoyed it · Found it deeply engaging and fulfilling
2. **How mentally fatigued do you feel after today's work?**
   Depleted · Fatigued · Neutral · Engaged · Invigorated
3. **How meaningful did your work feel today?**
   I felt disconnected from my work · I mostly felt like I was completing tasks · Some of my work felt meaningful · Most of my work felt purposeful · I felt I was genuinely growing through meaningful work
4. **How confident were you in directing your attention today?**
   I constantly questioned what I should be working on · I frequently felt pulled toward other responsibilities · I occasionally questioned my priorities · I was mostly confident in where my attention went · I could fully engage without worrying about neglected workstreams
5. **How much intellectual ownership did you retain today?** The scale stays on who made the decisions; the explain-back measures understanding.
   AI made most significant decisions for me · I understood AI's decisions after they were made · I participated meaningfully in decision-making · I independently formulated and evaluated significant decisions · I made the significant decisions myself and used AI to challenge them
6. **What did you learn today that you could explain tomorrow without notes?** Voice or text.
7. **Asked only if question 2 or 4 is low: What contributed most to unnecessary cognitive overhead today?** Multiple selection.
   Frequent context switching · Too many concurrent agents · Fear of neglecting other responsibilities · Excessive information consumption · Reviewing large AI responses · Reconstructing lost context · Unclear priorities · Unexpected work · Excessive decision-making · Lack of technical understanding · Time pressure · Threadline itself · Other

## Next morning, at intake

1–2 minutes.

- **Explain yesterday's answer to daily question 6, without notes.** Voice or text. This is graded later against the session record by an LLM that doesn't know which days were Threadline days. Its rubric is calibrated against a few of your own grades. The result is compared with your block-level predictions.
- **Anything to change about how you approach today?** This is a planning input, so it's asked where you plan.

## Weekly

About 10 minutes.

1. **Delayed recall** (generated from earlier work): reconstruct a significant decision from earlier this week without reviewing the conversation.
2. **What question would you now ask that you wouldn't have known to ask at the start of the week?**
3. **How sustainable did your working habits feel this week?**
   Completely unsustainable · Difficult to sustain · Manageable with effort · Mostly sustainable · Sustainable and intellectually energizing
4. **How did getting work done and becoming more capable relate this week?**
   Productivity consistently came at the expense of growth · Productivity generally took precedence · There was a reasonable balance · Growth was consistently incorporated into the work · Accomplishing work and developing myself felt mutually reinforcing
5. **How much do you trust Threadline's recommendations about where to direct your attention?**
   I routinely disregard them · I frequently verify them myself · I trust them in some circumstances · I generally trust them · I can confidently focus without monitoring other threads myself
6. **Did Threadline feel like another system you had to supervise?**
   Constantly · Frequently · Occasionally · Rarely · Never
7. **Where did you still depend on AI for thinking you could have done yourself?** Open.
8. **Where did Threadline get in the way of your engagement or enjoyment?** Open.
9. **What do you want to get better at next week?** Pick up to two, plus any subject. These become proposed development objectives that you confirm.
   Technical depth · Independent reasoning · Mathematical thinking · Architectural judgment · Problem formulation · Question formulation · Verbal articulation · Written articulation · Knowledge retention · Sustained attention · Intellectual synthesis · Decision-making · Intellectual closure

## Monthly

Every fourth weekly review, about 5 minutes more. Questions 2 and 3 are compared against the measured trends, and how far the self-assessment and the evidence diverge is itself tracked.

1. **If Threadline disappeared tomorrow, what would you miss most?**
2. **Compared with last month, how capable are you of asking the right questions at the right time in AI conversations?**
   Much less capable · Somewhat less capable · About the same · Somewhat more capable · Much more capable · Insufficient evidence to judge
3. **Compared with last month, how capable are you of independently reasoning through complex problems?** Same scale as question 2.
4. **Describe a moment when you demonstrated an intellectual capability you previously struggled with.**

## Dynamic follow-ups

At most one per reflection. Some are asked in the moment instead of at a checkpoint.

| Trigger | Follow-up |
| --- | --- |
| Reported intellectual improvement | What concrete experience demonstrates that improvement? |
| Reported mental fatigue | What activities contributed most to your fatigue? |
| High predicted understanding | Can you explain the concept without assistance? |
| Low predicted understanding | Which part remains unclear? |
| Unnecessary context switching (in the moment) | What did you believe would happen if you didn't switch? |
| Meaningful learning experience | What made that experience particularly valuable? |
| Strong enjoyment | What made the work enjoyable? |
| Poor enjoyment | What would have made the work more engaging? |
| Rejected recommendation (in the moment) | What did Threadline fail to account for? |
| Accepted learning opportunity | What can you now do that you couldn't before? |
| Unfinished objective | What prevented completion, and is it still worth pursuing? |
| Repeated knowledge gap | Would you like to make this a development objective? |
| Reported better question formulation | Give an example of a question you formulated yourself. |
| Growth-mode override (in the moment) | Why did you prefer efficient execution this time? |
| Occasional, rotating | What was the most intellectually rewarding moment of your day? |

## Logged signals instead of questions

| Construct | Signal |
| --- | --- |
| Focus | Switches and attempted switches per block, time to first switch |
| The urge to check | Attempted switches over weeks, plus in-the-moment switch reasons |
| Ownership | Share of consequential decisions where you stated a position before seeing the agent's; reveal-before-reasoning rate |
| Growth | Question-quality trend (judged by an LLM that doesn't know which days were Threadline days), repeated questions, issues raised before the agent hit them, explain-back scores |
| Productivity | Objectives completed vs. intended, carryover and expiry |
| Threadline's cost | Time in Threadline's interface, reflection duration, skip rate |
| Planning quality | Block proposals accepted or edited; estimate error, which is exact for agent durations |

## What was cut from the original bank, and why

- **Inferred from logs instead:** faculty checklists (the opportunity analyzer already tags faculties), alignment with intentions, use of agent windows, satisfaction with output.
- **Merged:** overwhelm, anxiety about unattended work and attention confidence became daily question 4. Weekly enjoyment and meaning comparisons are computed from daily data.
- **Replaced by predict-then-test:** block-level understanding and engagement self-ratings, and weekly capability self-ratings.
- **Moved:** "what prompted you to leave" moved to the moment of switching. Accuracy and value of suggestions are now captured in the moment through rejections and reveals. "Greatest contribution" became the monthly "what would you miss". "What should change tomorrow" moved to intake.
