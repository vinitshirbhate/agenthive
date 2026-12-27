"use client";

import type { ReactNode } from "react";
import { CircleHelp } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { statuses } from "@/lib/hive";

export function ErrorNotice({message}:{message:string}) {
  return message ? <Alert variant="destructive" className="error-notice"><CircleHelp/><AlertDescription>{message}</AlertDescription></Alert> : null;
}

export function Status({value}:{value:string}) {
  const label = statuses[value] ?? value.replaceAll("_", " ");
  return <Badge variant="outline" className="status" data-state={value}><span className="status-dot"/>{label}</Badge>;
}

export function EvidenceSheet({title,children,close}:{title:string;children:ReactNode;close:()=>void}) {
  return <Sheet open={true} onOpenChange={open=>{if (!open) close();}}>
    <SheetContent side="right" className="evidence-sheet">
      <SheetHeader><SheetTitle>{title}</SheetTitle><SheetDescription>Project evidence</SheetDescription></SheetHeader>
      <div className="evidence-body">{children}</div>
    </SheetContent>
  </Sheet>;
}
