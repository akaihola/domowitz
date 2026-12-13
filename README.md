# Domowitz

> This is a prototype developed using AI coding agents and not intended for production use.

Find a YouTube piano performance, preview it, then watch it while the Bösendorfer plays along.

## Planning

See the [first player decisions][map].

We use [Matt Pocock’s Wayfinder][wayfinder] for design questions that span sessions.
The skill lives in a local clone, outside version control.

<details>
<summary>Install in a new checkout</summary>

Run these commands from the repository root.

```bash
git clone https://github.com/mattpocock/skills .agents/vendor/mattpocock-skills
mkdir -p .agents/skills .claude/skills
for path in engineering/{wayfinder,research,domain-modeling,prototype} productivity/grilling; do
    name=${path##*/}
    ln -s "../vendor/mattpocock-skills/skills/$path" ".agents/skills/$name"
    ln -s "../../.agents/skills/$name" ".claude/skills/$name"
    printf "/.agents/skills/%s\n/.claude/skills/%s\n" "$name" "$name" >> .git/info/exclude
done
echo /.agents/vendor/mattpocock-skills >> .git/info/exclude
```

</details>

[wayfinder]: https://github.com/mattpocock/skills/tree/main/skills/engineering/wayfinder

[map]: .scratch/first-player/map.md?f
