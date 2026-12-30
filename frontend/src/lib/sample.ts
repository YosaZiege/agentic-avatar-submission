export interface CodePreset {
  id: string
  label: string
  tag: string
  code: string
}

export const SAMPLE_BUGGY = `def append_item(value, items=[]):
    items.append(value)
    return items


def total(values):
    result = 0
    for i in range(len(values) + 1):
        result += values[i]
    return result
`

export const CODE_PRESETS: CodePreset[] = [
  {
    id: 'mutable-and-offbyone',
    label: 'Mutable default & off-by-one',
    tag: '2 bugs',
    code: SAMPLE_BUGGY,
  },
  {
    id: 'mutable-default',
    label: 'Mutable default argument',
    tag: 'B006',
    code: `def append_item(value, items=[]):
    items.append(value)
    return items
`,
  },
  {
    id: 'missing-zero-guard',
    label: 'Division by zero on empty list',
    tag: 'boundary',
    code: `def average(values):
    return sum(values) / len(values)
`,
  },
  {
    id: 'none-attribute',
    label: 'None attribute crash',
    tag: 'logic',
    code: `def normalize_name(user):
    name = user.get("name")
    return name.strip().lower()
`,
  },
  {
    id: 'boolean-logic',
    label: 'Broken range check (or vs and)',
    tag: 'logic',
    code: `def is_teen(age):
    return age > 12 or age < 20
`,
  },
  {
    id: 'infinite-loop',
    label: 'Infinite loop (sandbox timeout)',
    tag: 'timeout',
    code: `def countdown(n):
    while n > 0:
        print(n)
    return 0
`,
  },
  {
    id: 'syntax-error',
    label: 'Syntax error (fast AST halt)',
    tag: 'syntax',
    code: `def broken(:
    return 42
`,
  },
]
