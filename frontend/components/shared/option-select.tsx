"use client";

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";

interface Option<V extends string> {
  value: V;
  label: string;
}

/** Single-value select over a fixed option list (shows the option's label, not its value, in the trigger). */
export function OptionSelect<V extends string>({
  options,
  value,
  onChange,
  className,
  ...aria
}: {
  options: readonly Option<V>[];
  value: V;
  onChange: (value: V) => void;
  className?: string;
  id?: string;
  "aria-label"?: string;
  "aria-invalid"?: boolean;
  "aria-describedby"?: string;
}) {
  return (
    <Select
      items={options.map((o) => ({ value: o.value, label: o.label }))}
      value={value}
      onValueChange={(v) => v !== null && onChange(v as V)}
    >
      <SelectTrigger className={cn("w-full", className)} {...aria}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value}>
            {o.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
