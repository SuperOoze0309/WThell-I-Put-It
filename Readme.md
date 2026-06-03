# WTHELL I F**KING PUT IT
# 我TM放哪去了

A local-first object memory system for finding misplaced everyday items.  
一个本地优先的物品记忆系统，用来帮人找回那些“刚刚还在这儿”的日常物品。

> What if there was a not-so-smart but extremely reliable friend who simply remembered where things were?
> 如果有个不一定聪明、但记性特别好的朋友，能牢牢记住东西放哪了，会不会就够了？

## Concept / 核心想法

This project started from a very simple need: people often lose things not because the objects are hidden, but because nobody remembers the last moment they appeared.

这个项目来自一个很简单的需求：很多东西不是“真的丢了”，只是没人记得它最后一次出现在哪里。

This project was inspired by someone close to me who has a remarkable talent for making everyday objects temporarily disappear.

这个项目的灵感来自我身边一个很擅长让日常物品“临时消失”的人。

The idea is to build a small local memory layer for the physical world. It does not need to be a super-intelligent AI assistant. In the earliest version, it may only need mature object recognition, timestamps, location zones, and a searchable timeline.

这个项目想给现实世界加一层本地记忆。它不一定需要一个特别聪明的大模型。最早的版本里，成熟的识图、时间戳、区域记录和可搜索时间线，也许就已经足够有用。

My cats definitely cannot remember where things are. So maybe a small local system should.

我的几只猫显然记不住东西放哪了（虽然他们真能扒拉出来远古的东西例如不知道什么时候不见的数据线）。所以也许该让一个本地小朋友来记。

## What It Tries to Solve / 想解决什么

Examples of things people often misplace:
常见会被弄丢的东西：

- phone / 手机
- earbuds / 耳机
- fitness band / 手环
- ID card / 身份证
- bank card / 银行卡
- marker / 记号笔
- water bottle / 水杯
- walking stick / 拐杖
- tools / 工具
- keys / 钥匙
- USB drive / U盘

The goal is simple:

**Ask where something is, and the system tells you where it last saw it.**

目标很简单：

**你问系统某个东西在哪，系统能告诉你它最后在哪看到了这玩意**

## Local-First / 本地优先

This project is designed to run locally first because home camera data is private.

这个项目优先设计成本地运行，因为家庭摄像头数据非常私人。

Core principles:

- no cloud required for core features
- local storage by default
- user-owned object history
- useful even with a small model or no LLM at all

核心原则：

- 核心功能不依赖云端
- 默认本地存储
- 用户拥有自己的物品历史
- 即使用小模型，甚至不用大语言模型，也应该能工作

## MVP Direction / MVP 方向

The first prototype should be small and boring on purpose.

第一版原型应该故意做小、做简单。

Possible MVP:

- one fixed camera
- one desk, shelf, or entrance area
- several tracked objects
- local image snapshots
- object appearance timeline
- simple text search

可能的 MVP：

- 一个固定摄像头
- 一个桌面、储物架或玄关区域
- 少量追踪物品
- 本地图片快照
- 物品出现时间线
- 简单文本搜索

## Project Status / 项目状态

Early concept and prototype planning.

目前处于早期概念与原型规划阶段。

The current focus is to define the product logic, data structure, and minimum viable prototype before building the full system.

当前重点是在正式实现前，先明确产品逻辑、数据结构和最小可行原型。

## License / 许可证

Not decided yet.

暂未决定。