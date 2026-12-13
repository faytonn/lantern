// Questions may be HTML (images, video, formatting). Render sanitised; elsewhere use the plain-text form.
import DOMPurify from "dompurify";
import { useMemo } from "react";

import { cx } from "@/components/ui";
import type { Question } from "@/types/api";

export function plainQuestion(q: Pick<Question, "title" | "text" | "text_format">): string {
  if (q.title) return q.title;
  if (q.text_format !== "html") return q.text;
  const doc = new DOMParser().parseFromString(q.text, "text/html");
  return (doc.body.textContent ?? "").replace(/\s+/g, " ").trim() || "(media question)";
}

export function QuestionText({ question, className }: { question: Pick<Question, "title" | "text" | "text_format">; className?: string }) {
  const html = useMemo(
    () =>
      question.text_format === "html"
        ? DOMPurify.sanitize(question.text, { ADD_TAGS: ["video", "source", "audio"], ADD_ATTR: ["controls", "src", "poster"], FORBID_TAGS: ["style", "form", "input"] })
        : null,
    [question.text, question.text_format],
  );
  return (
    <div className={className}>
      {question.title && <div className="font-semibold">{question.title}</div>}
      {html !== null ? (
        <div className={cx("question-html", question.title && "mt-0.5 font-normal")} dangerouslySetInnerHTML={{ __html: html }} />
      ) : (
        <div className={cx(question.title && "mt-0.5 font-normal")}>{question.text}</div>
      )}
    </div>
  );
}
