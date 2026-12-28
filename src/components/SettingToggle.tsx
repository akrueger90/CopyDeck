import { Field, Focusable, PanelSectionRow, Toggle } from "@decky/ui";

export const SettingToggle = (props: {
  label: string;
  description: string;
  value: boolean;
  onChange: (v: boolean) => void;
}) => (
  <PanelSectionRow>
    <Field
      label={<span style={{ fontSize: 13 }}>{props.label}</span>}
      description={<span style={{ fontSize: 11, color: "#888" }}>{props.description}</span>}
    >
      <Focusable>
        <Toggle value={props.value} onChange={props.onChange} />
      </Focusable>
    </Field>
  </PanelSectionRow>
);
