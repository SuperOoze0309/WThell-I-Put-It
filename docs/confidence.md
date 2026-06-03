Confidence Score / 置信度说明

This document explains what the confidence field means in this project.

本文解释本项目中 confidence 字段的含义。

In short: confidence is how loudly the system says:

简单来说，confidence 表示系统在多大程度上敢说：

"I think I saw this thing there."

“我觉得我刚才在那儿看见这玩意了。”

It is not magic. It is not truth. It is not a tiny electronic detective wearing sunglasses.
It is just a reliability score for one observation.

它不是魔法，不是真理，也不是一个戴墨镜的狄仁杰（虽然他不可能戴墨镜）。
它只是某一次观察记录的可靠程度。

1. Basic Meaning / 基本含义

confidence is a number between 0.0 and 1.0.

confidence 是一个介于 0.0 到 1.0 之间的数字。

Example:

示例：

{ "object": "Apple Pencil", "location": "sofa", "timestamp": "2026-06-03 16:40:00", "confidence": 0.78, "source": "manual_demo", "note": "near the black backpack" } 

In this example, 0.78 means the system is reasonably confident that an Apple Pencil was observed near the sofa at that time.

在这个例子里，0.78 表示系统比较有把握地认为：当时 Apple Pencil 出现在沙发附近。

But it does not mean the Apple Pencil is still there.
A cat, a human, gravity, or the dark hand of chaos may have moved it since then.

但这并不代表 Apple Pencil 现在一定还在那里。
猫、人类、重力，或者地板小精灵，都可能已经把它吃了。

2. What Confidence Is / Confidence 是什么

Confidence is a score for one observation record.

Confidence 是针对某一条观察记录的评分。

It may describe how reliable the system thinks this record is based on things like:

它可以用来描述系统认为这条记录有多可靠，例如基于：

whether the object was clearly visible
物体是否清晰可见

whether the object was partly covered
物体是否被遮挡

whether the image was blurry
画面是否模糊

whether the lighting was terrible
光线是否烂得像地下室土豆监控

whether multiple frames agreed
多帧画面是否互相支持

whether the object detector was confident
视觉识别模型本身是否有把握

whether the user manually confirmed or corrected it
用户是否手动确认或修正过

A higher score means the observation is more likely to be useful.

分数越高，代表这条记录越可能有参考价值。

3. What Confidence Is NOT / Confidence 不是什么

Confidence is not a guarantee.

Confidence 不是保证。

It does not mean:

它不代表：

the object is still there
物体现在仍然在那里

the object was identified perfectly
物体一定被完美识别了

the location is exact to the centimeter
位置精确到厘米级

the system understands the whole room
系统完整理解了整个房间

the AI has achieved enlightenment
AI 已经原地飞升成神了

your cat is innocent
你的猫是无辜的

A confidence score only describes the reliability of a past observation.
It does not control the future, rewrite reality, or prevent cats from performing advanced object relocation research.

置信度只描述过去某次观察的可靠程度。
它不能控制未来，不能改写现实，也不能阻止猫把你的东西乱丢。

4. Suggested Score Ranges / 推荐分数范围

These ranges are not strict laws. They are suggested meanings for early development.

下面的范围不是铁律，只是早期开发时建议使用的语义。

ScoreEnglish Meaning中文含义0.90 - 1.00Very likely correct非常可能正确0.70 - 0.89Probably correct大概率正确0.50 - 0.69Uncertain but possible不确定，但有可能0.30 - 0.49Weak evidence证据较弱0.00 - 0.29Very unreliable非常不可靠 

Example interpretations:

示例解释：

"confidence": 0.95 

The object was probably clear, visible, and easy to identify.
物体大概率清晰可见，而且容易识别。

"confidence": 0.62 

The system may have seen it, but the result should be treated carefully.
系统可能看见了它，但这个结果需要谨慎看待。

"confidence": 0.21 

This is basically the system whispering from inside a fog machine.
这基本上等于系统站在烟雾机里小声嘀咕：我好像看见了点什么。

5. Early Prototype Behavior / 早期原型中的行为

In the early demo version, confidence values may be manually written or simulated.

在早期 demo 版本中，confidence 可能是手动填写或模拟出来的。

For example:

例如：

{ "object": "keys", "location": "entry table", "timestamp": "2026-06-03 16:32:00", "confidence": 0.91, "source": "manual_demo", "note": "next to the cat treats" } 

This does not mean a real vision model has already produced the score.
It only shows what a future memory record may look like.

这并不代表已经有真实视觉模型生成了这个分数。
它只是用来展示未来记忆记录可能长什么样。

Early prototype confidence is allowed to be a placeholder.
But it should still be written with reasonable meaning.

早期原型里的 confidence 可以是占位符。
但它仍然应该尽量有合理含义，而不是随手乱写一个宇宙彩票数字。

6. Future Confidence Calculation / 未来可能的计算方式

In a real version, confidence may be calculated from multiple signals.

在真实版本中，confidence 可以由多个信号综合计算。

Possible signals include:

可能的信号包括：

Object Detection Confidence / 物体识别置信度

If the vision model says it is 92% sure that the object is an Apple Pencil, this can contribute to the final confidence.

如果视觉模型认为它有 92% 的把握识别出 Apple Pencil，这可以作为最终 confidence 的一部分。

Visibility / 可见程度

A fully visible object should receive a higher score than an object half-buried under notebooks, cables, socks, or whatever the desk ecosystem has evolved into.

完全可见的物体应该比半埋在笔记本、电线、袜子，或者桌面生态系统里的物体获得更高分。

Image Quality / 图像质量

Blurry frames, dark lighting, glare, motion blur, and potato-camera moments should reduce confidence.

画面模糊、光线很差、反光、运动拖影，以及土豆摄像头时刻，都应该降低 confidence。

Temporal Consistency / 时间一致性

If the object appears in the same location across several frames, confidence should increase.

如果物体在连续多帧中都出现在同一位置，confidence 应该提高。

Location Stability / 位置稳定性

If the object stays on the same table for ten minutes, it is more reliable than a single-frame sighting where the object may just be passing through reality.

如果物体在同一张桌子上稳定出现了十分钟，那比只在一帧里闪现一下可靠得多。

Manual Confirmation / 人工确认

If the user confirms that the object was correctly identified, confidence can be boosted.

如果用户确认识别正确，可以提高 confidence。

If the user corrects the system, that correction should be treated as stronger evidence than the model's guess.

如果用户修正了系统，那么用户修正应该比模型猜测更可信。

7. Possible Formula / 一个可能的公式

This project does not require a fixed formula yet.

本项目目前不强制使用固定公式。

But a future version may use something like:

但未来版本可能使用类似这样的方式：

final_confidence = object_detection_score * 0.40 + visibility_score * 0.20 + image_quality_score * 0.15 + temporal_consistency * 0.15 + user_confirmation * 0.10 

This is only a design example, not a final rule.

这只是设计示例，不是最终规则。

The most important point is that confidence should be explainable.
If the system says 0.91, it should have a reason.
If it says 0.32, it should probably sound a little embarrassed.

最重要的是：confidence 应该可以解释。
如果系统说 0.91，它应该有理由。
如果系统说 0.32，它最好表现得谦虚一点。

8. How the System Should Speak / 系统应该怎么说话

The system should not pretend to be certain when it is not.

系统不应该在没把握的时候假装自己很确定。

Good response:

好的回答：

I last saw your Apple Pencil near the sofa at 16:40. Confidence: 0.78. It may be near the black backpack.

我最后一次看到你的 Apple Pencil 是 16:40，在沙发附近。置信度：0.78。它可能在黑色背包旁边。

Better response when confidence is low:

低置信度时更好的回答：

I may have seen your keys near the entry table, but the confidence is low. You may want to check that area first.

我可能在玄关桌附近看到过你的钥匙，但置信度较低。你可以先检查那一片。

Bad response:

不好的回答：

Your keys are definitely on the entry table.

你的钥匙绝对在玄关桌上。

Why bad?

为什么不好？

Because unless the system has tiny robot arms and has physically guarded the keys since the last observation, it should not speak like a courtroom witness.

因为除非系统长出了小机器人手臂，并且从上次观察后一直替你看守钥匙，否则它不应该说得像法庭证人一样肯定。

9. Design Principle / 设计原则

This project should prefer honest uncertainty over fake precision.

本项目应该优先选择诚实的不确定性，而不是虚假的精确感。

A useful memory system does not need to sound like an all-knowing god.
It only needs to be helpful, traceable, and humble enough to admit:

一个有用的记忆系统不需要听起来像全知全能的神。
它只需要有帮助、可追踪，并且足够诚实地承认：

"I saw something that looked like your Apple Pencil near the sofa. Here is when I saw it. Here is how confident I am."

“我看到一个像 Apple Pencil 的东西在沙发附近。这是我看到它的时间，这是我的把握程度。”

That is enough.

就这样。

Reality is messy. Rooms are messy. Desks are ancient battlefields.
The confidence score exists because the system should respect that messiness instead of pretending the world is a clean spreadsheet.

一大堆东西乱七八糟堆在一起像鸡窝一样的时候，
confidence 存在的意义，就是让系统尊重这种猪圈，而不是假装这里井井有条-那不可能你说呢？