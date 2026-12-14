# SQL Performance Lab

Two SQL queries can return the same answer and have very different costs. I’m building this project to investigate that gap: create a realistic workload, inspect what the database does, try a change, and measure whether it helped.

The examples will use a fictional e-commerce system, with synthetic customers, products, orders, inventory, and payments. The goal is to make each experiment repeatable and explain the trade-offs, including cases where an optimization does not help.

## Status

This repository currently contains the project foundation. There is no runnable application yet: databases, schemas, data generation, benchmarks, API, and dashboard are still planned.

## Planned direction

The initial database targets are Oracle Database Free, PostgreSQL, and MySQL, running locally with Docker Compose. Python will handle benchmark orchestration and the planned FastAPI service; the planned dashboard will use React and TypeScript. Versions and dependencies will be selected and pinned as these parts are implemented.

Experiments are expected to compare equivalent results and record the conditions behind each measurement: data size and seed, database version, configuration, hardware limits, repetitions, and cache state. The project will report measured results with their limitations rather than treating one run as a universal answer.

## Running the project

There is nothing to run yet. Setup instructions will be added when the first runnable component is available.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
