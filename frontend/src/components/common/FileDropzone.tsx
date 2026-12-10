import { useRef, useState, type DragEvent } from 'react';
import { CheckCircle2, FileSpreadsheet, Trash2, UploadCloud } from 'lucide-react';

interface FileDropzoneProps {
  title: string;
  description: string;
  file: File | null;
  onSelect: (file: File | null) => void;
  inputId: string;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function FileDropzone({
  title,
  description,
  file,
  onSelect,
  inputId,
}: FileDropzoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    const dropped = e.dataTransfer.files?.[0];
    if (dropped) onSelect(dropped);
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      className={`rounded-xl border-2 border-dashed p-6 transition-colors ${
        dragging
          ? 'border-[#1B4332] bg-[#E9F5EE]/60'
          : file
            ? 'border-emerald-300 bg-emerald-50/40'
            : 'border-slate-300 bg-white hover:border-slate-400'
      }`}
    >
      <input
        ref={inputRef}
        id={inputId}
        type="file"
        accept=".xlsx,.xls"
        className="hidden"
        onChange={(e) => onSelect(e.target.files?.[0] ?? null)}
      />

      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <div
            className={`p-2.5 rounded-lg ${
              file ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-600'
            }`}
          >
            {file ? <FileSpreadsheet className="w-5 h-5" /> : <UploadCloud className="w-5 h-5" />}
          </div>
          <div>
            <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
            <p className="mt-0.5 text-xs text-slate-500">{description}</p>
          </div>
        </div>
        {file && (
          <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
            <CheckCircle2 className="w-4 h-4" />
            Ready
          </span>
        )}
      </div>

      {file ? (
        <div className="mt-4 p-3 rounded-lg bg-white border border-slate-200 flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium text-slate-800 truncate">{file.name}</p>
            <p className="text-xs text-slate-500">{formatBytes(file.size)}</p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="px-2.5 py-1.5 text-xs font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-md"
            >
              Replace
            </button>
            <button
              type="button"
              onClick={() => {
                if (inputRef.current) inputRef.current.value = '';
                onSelect(null);
              }}
              className="p-1.5 text-slate-400 hover:text-red-600 rounded-md"
              aria-label={`Remove ${title}`}
            >
              <Trash2 className="w-4 h-4" />
            </button>
          </div>
        </div>
      ) : (
        <div className="mt-4 flex flex-col items-center justify-center py-4 text-center">
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            className="px-3.5 py-2 rounded-lg text-xs font-medium bg-[#E9F5EE] text-[#1B4332] hover:bg-[#D8F3DC] focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
          >
            Choose Excel File
          </button>
          <p className="mt-2 text-[11px] text-slate-400">
            or drag & drop here (.xlsx, .xls OOXML)
          </p>
        </div>
      )}
    </div>
  );
}
