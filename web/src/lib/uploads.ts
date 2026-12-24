export type Upload = { name: string; data: string };
export type ModelChoice = { id: string; label: string; efforts: string[]; images: boolean };
export const fileTypes =
  ".png,.jpg,.jpeg,.webp,.md,.txt,.csv,.json,.pdf,.docx,.py,.log,.js,.ts,.yml,.yaml,.html,.xml";
export function appendFiles(existing: File[], incoming: FileList, images = true) {
  const next = [...existing, ...Array.from(incoming)];
  if (next.length > 5 || next.reduce((n, f) => n + f.size, 0) > 6 * 1024 * 1024)
    throw new Error("最多 5 个附件，合计不超过 6 MB");
  for (const file of next) {
    const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (!file.size || file.name.length > 180 || !fileTypes.split(",").includes(ext))
      throw new Error("请选择非空图片、PDF、DOCX、文本或代码文件");
    if (!images && [".jpg", ".jpeg", ".png", ".webp"].includes(ext)) throw new Error("所选模型不支持图片");
  }
  return next;
}

export function encodeFiles(files: File[]): Promise<Upload[]> {
  return Promise.all(
    files.map(
      (file) =>
        new Promise<Upload>((resolve, reject) => {
          const reader = new FileReader();
          reader.onerror = () => reject(new Error("附件读取失败，请重新选择"));
          reader.onload = () => resolve({ name: file.name, data: String(reader.result).split(",")[1] });
          reader.readAsDataURL(file);
        }),
    ),
  );
}
