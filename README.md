# Domowitz

> This is a prototype developed using AI coding agents and not intended for production use.

Find a YouTube piano performance, preview it, then watch it while the Bösendorfer plays along.

## Planning

We use [Matt Pocock’s Wayfinder][wayfinder] for design questions that span sessions.
The skill lives in a local clone, outside version control.

<details>
<summary>Install in a new checkout</summary>

Run these commands from the repository root.

```bash
git clone https://github.com/mattpocock/skills .agents/vendor/mattpocock-skills
mkdir -p .agents/skills .claude/skills
ln -s ../vendor/mattpocock-skills/skills/engineering/wayfinder .agents/skills/wayfinder
ln -s ../../.agents/skills/wayfinder .claude/skills/wayfinder
cat >> "$(git rev-parse --git-path info/exclude)" <<'EXCLUDES'
/.agents/vendor/mattpocock-skills
/.agents/skills/wayfinder
/.claude/skills/wayfinder
EXCLUDES
```

</details>

[wayfinder]: https://github.com/mattpocock/skills/tree/main/skills/engineering/wayfinder
