---
title: Performance testing basics
tags: performance,non-functional
aliases: performance testing,load testing,stress testing,performance
---
Performance testing measures speed, capacity and stability under load. It answers questions like how many users the system can handle and how fast it responds when they arrive.

## Types
- Load test: expected traffic, to confirm targets are met.
- Stress test: beyond expected traffic, to find the breaking point and how the system fails.
- Soak test: normal load for hours, to find leaks and slow degradation.
- Spike test: sudden bursts.

## Measure the right things
- Response time percentiles (p50, p95, p99), not just averages.
- Throughput (requests per second) and error rate.
- Resource use: CPU, memory, database connections.

## Good practice
Define targets first ("p95 under 500 ms at 50 users"). Test in an environment close to production, with realistic data, and change one thing at a time.
