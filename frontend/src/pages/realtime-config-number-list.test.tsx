import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { expect, it, vi } from "vitest";
import { RealtimeConfigNumberList } from "./realtime-config-number-list";

it("edits offsets in order and distinguishes pending from an empty list", async () => {
  const user = userEvent.setup();
  const publish = vi.fn();
  function Draft() {
    const [values, setValues] = useState<number[] | null>(null);
    return (
      <MantineProvider>
        <RealtimeConfigNumberList label="补取偏移秒数" values={values} onChange={(next) => { setValues(next); publish(next); }} />
      </MantineProvider>
    );
  }
  render(<Draft />);
  expect(screen.getByText("待实测")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "只尝试首次请求" }));
  expect(publish).toHaveBeenLastCalledWith([]);
  const addition = screen.getByRole("textbox", { name: "新增补取偏移" });
  await user.type(addition, "6");
  await user.click(screen.getByRole("button", { name: "添加" }));
  await user.type(addition, "15");
  await user.click(screen.getByRole("button", { name: "添加" }));
  expect(publish).toHaveBeenLastCalledWith([6, 15]);
  await user.click(screen.getByRole("button", { name: "移除第 1 次补取" }));
  expect(publish).toHaveBeenLastCalledWith([15]);
  await user.click(screen.getByRole("button", { name: "设为待测" }));
  expect(publish).toHaveBeenLastCalledWith(null);
});
