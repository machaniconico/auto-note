import { cn } from "@/lib/utils";
import { LEVEL_TONES, type Report } from "./types";

/** レポートの text は整形し直さず、等幅・空白保持のまま見せる。level は通知の色になる。 */
export function ReportView({ report, label = "チェック結果" }: { report: Report; label?: string }) {
  const tone = LEVEL_TONES[report.level];
  return (
    <section className={cn("report notice", `notice-${tone}`)} data-tone={tone} aria-label={label}>
      <pre className="report-text">{report.text}</pre>
    </section>
  );
}
