import { ContextMenu } from '@base-ui/react/context-menu';
import { Button } from '@constructive-io/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from '@constructive-io/ui/dropdown-menu';
import { ChevronDown, ClipboardCopy, Copy, Ellipsis, FolderInput, FolderOpen, File, Files, FolderOutput, Trash2, Undo2 } from 'lucide-react';
import type { ReactNode } from 'react';

import { Tip } from '../shared/Tip';
import { count } from '../shared/words';
import type { Action, FileRow, Listing } from './types';

/** What a menu can ask the page for. */
export type Asks = {
  act(action: Action): void;
  /** Show a file, the folder or the floor in the file manager. */
  reveal(what: { i: number } | { what: 'folder' | 'floor' }): void;
  /** Put a file's path, or the folder's, where it can be pasted. */
  copyPath(file: FileRow | null): void;
};

/** Said wherever somebody would look for a way to delete: there is none, and what there is instead. */
function NoDelete() {
  return (
    <div className="flex max-w-72 items-start gap-2 px-2 py-1.5 text-xs text-muted-foreground" data-slot="no-delete">
      <Trash2 className="mt-0.5 size-3.5 shrink-0" />
      <span>Nothing is ever deleted here. Reject a file, then move it to the cutting room floor: that is the bin, and it can be brought back.</span>
    </div>
  );
}

/** What can be done with one file, or with the files selected: the same in every menu that offers it. */
export function FileItems({ files, listing, asks, where = true }: { files: FileRow[]; listing: Listing; asks: Asks; where?: boolean }) {
  const one = files.length === 1 ? files[0] : null;
  const here = files.filter((file) => !file.floor);
  const there = files.filter((file) => file.floor);
  const these = one ? '' : ` ${files.length}`;
  return (
    <>
      {one && where && (
        <>
          <DropdownMenuItem onClick={() => asks.reveal({ i: one.i })} data-slot="file-reveal">
            <FolderOpen />
            Show in {listing.manager}
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => asks.copyPath(one)}>
            <ClipboardCopy />
            Copy path
          </DropdownMenuItem>
          <DropdownMenuSeparator />
        </>
      )}
      {here.length > 0 && (
        <DropdownMenuItem onClick={() => asks.act({ kind: 'copy', what: 'selection', files: here })} data-slot="file-copy">
          <Copy />
          Copy{these} to a folder…
        </DropdownMenuItem>
      )}
      {here.length > 0 && (
        <DropdownMenuItem onClick={() => asks.act({ kind: 'move', files: here })} data-slot="file-move">
          <FolderInput />
          Move{these} to a folder…
        </DropdownMenuItem>
      )}
      {here.length > 0 && (
        <DropdownMenuItem onClick={() => asks.act({ kind: 'floor', files: here })} data-slot="file-floor">
          <Trash2 />
          Move{these} to the cutting room floor…
        </DropdownMenuItem>
      )}
      {there.length > 0 && (
        <DropdownMenuItem onClick={() => asks.act({ kind: 'back', files: there })} data-slot="file-back">
          <Undo2 />
          Bring{one ? '' : ` ${there.length}`} back from the floor…
        </DropdownMenuItem>
      )}
      <DropdownMenuSeparator />
      <NoDelete />
    </>
  );
}

/** Everything that copies or moves files, in one place in the header. */
const Count = ({ children }: { children: ReactNode }) => <span className="ms-auto shrink-0 ps-3 text-xs whitespace-nowrap text-muted-foreground">{children}</span>;

export function ExportMenu({
  listing,
  files,
  selection,
  loupe,
  asks,
  primary = false,
}: {
  listing: Listing;
  files: FileRow[];
  selection: FileRow[];
  /** One file is shown, and is what "selected" means. */ loupe: boolean;
  asks: Asks;
  /** Everything is rated: this is what comes next, and looks it. */ primary?: boolean;
}) {
  const here = files.filter((file) => !file.floor);
  const picks = here.filter((file) => file.flag === 'pick').length;
  const rejected = here.filter((file) => file.flag === 'reject').length;
  const floor = files.length - here.length;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant={primary ? 'default' : 'outline'} size="sm" data-slot="export-menu" data-primary={primary ? '' : undefined} aria-label="Export and move">
          <FolderOutput />
          <span className="max-sm:hidden">Export &amp; move</span>
          <ChevronDown className="opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-88 max-w-[calc(100vw-1rem)]" data-slot="export-menu-content">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Copy, to hand over</DropdownMenuLabel>
          <DropdownMenuItem onClick={() => asks.act({ kind: 'copy', what: picks ? 'picks' : 'stars', files: selection.filter((file) => !file.floor) })} data-slot="menu-copy">
            <Copy />
            Copy picks to a folder…
            <Count>{picks ? count(picks, 'pick') : 'none yet'}</Count>
          </DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Move</DropdownMenuLabel>
          <DropdownMenuItem disabled={!selection.some((file) => !file.floor)} onClick={() => asks.act({ kind: 'move', files: selection.filter((file) => !file.floor) })} data-slot="menu-move">
            <FolderInput />
            {loupe ? 'Move this file to a folder…' : 'Move selected to a folder…'}
            <Count>{selection.length ? (loupe ? 'the file shown' : `${selection.length} selected`) : 'none selected'}</Count>
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => asks.act({ kind: 'floor', files: null })} data-slot="menu-floor">
            <Trash2 />
            Move rejected to the floor…
            <Count>{rejected ? `${rejected} rejected` : 'none rejected'}</Count>
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => asks.act({ kind: 'back', files: null })} data-slot="menu-back">
            <Undo2 />
            Bring back from the floor…
            <Count>{floor ? `${floor} there` : 'none there'}</Count>
          </DropdownMenuItem>
          <DropdownMenuSub>
            <DropdownMenuSubTrigger disabled={!selection.length} data-slot="menu-selected" className="gap-2">
              {loupe ? <File className="size-4 text-muted-foreground" /> : <Files className="size-4 text-muted-foreground" />}
              {loupe ? 'The file shown' : `The ${selection.length ? count(selection.length, 'selected file') : 'selected files'}`}
            </DropdownMenuSubTrigger>
            <DropdownMenuSubContent className="w-72">{selection.length > 0 && <FileItems files={selection} listing={listing} asks={asks} />}</DropdownMenuSubContent>
          </DropdownMenuSub>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Find</DropdownMenuLabel>
          <DropdownMenuItem onClick={() => asks.reveal({ what: 'folder' })} data-slot="menu-reveal">
            <FolderOpen />
            Show this folder in {listing.manager}
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => asks.reveal({ what: 'floor' })}>
            <FolderOpen />
            Open the cutting room floor in {listing.manager}
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => asks.copyPath(null)}>
            <ClipboardCopy />
            Copy the folder’s path
          </DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <NoDelete />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** The same things for the file shown, beside its name. */
export function FileMenu({ file, listing, asks }: { file: FileRow; listing: Listing; asks: Asks }) {
  return (
    <DropdownMenu>
      <Tip text="Show, copy or move this file">
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon-sm" aria-label="Show, copy or move this file" data-slot="file-menu">
            <Ellipsis />
          </Button>
        </DropdownMenuTrigger>
      </Tip>
      <DropdownMenuContent align="start" side="top" className="w-72" data-slot="file-menu-content">
        <FileItems files={[file]} listing={listing} asks={asks} />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

// The look of the library's menu, for the one that opens where the pointer is.
const POPUP =
  'bg-popover text-popover-foreground origin-(--transform-origin) min-w-40 w-72 overflow-hidden rounded-md border p-1 shadow-lg outline-none transition-[scale,opacity] duration-150 ease-out data-starting-style:scale-95 data-ending-style:scale-95 data-starting-style:opacity-0 data-ending-style:opacity-0 motion-reduce:transition-none';

/** Whatever is inside answers a right click with the menu of the files it was made on. */
export function FileContext({ files, listing, asks, children, className }: { files: FileRow[]; listing: Listing; asks: Asks; children: ReactNode; className?: string }) {
  return (
    <ContextMenu.Root>
      <ContextMenu.Trigger className={className}>{children}</ContextMenu.Trigger>
      <ContextMenu.Portal>
        <ContextMenu.Positioner className="z-50 outline-none">
          <ContextMenu.Popup className={POPUP} data-slot="context-menu">
            {files.length > 0 ? (
              <>
                {files.length > 1 && <DropdownMenuLabel>{count(files.length, 'file')} selected</DropdownMenuLabel>}
                <FileItems files={files} listing={listing} asks={asks} />
              </>
            ) : (
              <DropdownMenuItem onClick={() => asks.reveal({ what: 'folder' })}>
                <FolderOpen />
                Show this folder in {listing.manager}
              </DropdownMenuItem>
            )}
          </ContextMenu.Popup>
        </ContextMenu.Positioner>
      </ContextMenu.Portal>
    </ContextMenu.Root>
  );
}
