import { Button, Group, NumberInput, Stack, Text } from "@mantine/core";
import { useState } from "react";

export function RealtimeConfigNumberList({
  label,
  values,
  onChange,
}: {
  label: string;
  values: number[] | null;
  onChange: (values: number[] | null) => void;
}) {
  const [addition, setAddition] = useState<number | string>("");
  const entries = values ?? [];

  return (
    <Stack gap="xs">
      <Text fw={600} size="sm">{label}</Text>
      {values === null && <Text size="sm" c="dimmed">待实测</Text>}
      {values?.length === 0 && <Text size="sm" c="dimmed">只尝试首次请求</Text>}
      {entries.map((offset, index) => (
        <Group key={index} gap="xs" align="end">
          <NumberInput
            label={`第 ${index + 1} 次补取`}
            value={offset}
            min={1}
            allowDecimal={false}
            onChange={(value) => {
              if (typeof value === "number" && Number.isInteger(value)) {
                onChange(entries.map((item, position) => position === index ? value : item));
              }
            }}
          />
          <Button variant="subtle" size="xs" aria-label={`移除第 ${index + 1} 次补取`}
            onClick={() => onChange(entries.filter((_, position) => position !== index))}>
            移除
          </Button>
        </Group>
      ))}
      <Group gap="xs" align="end">
        <NumberInput label="新增补取偏移" value={addition} onChange={setAddition} min={1} allowDecimal={false} />
        <Button
          variant="light"
          size="xs"
          disabled={typeof addition !== "number" || !Number.isInteger(addition) || addition <= 0}
          onClick={() => {
            if (typeof addition === "number") {
              onChange([...entries, addition]);
              setAddition("");
            }
          }}
        >
          添加
        </Button>
      </Group>
      <Group gap="xs">
        <Button variant="subtle" size="xs" onClick={() => onChange([])}>只尝试首次请求</Button>
        <Button variant="subtle" size="xs" onClick={() => onChange(null)}>设为待测</Button>
      </Group>
    </Stack>
  );
}
