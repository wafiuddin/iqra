# A shelf for reading and a folder for your ebooks

**Your library** holds the books you convert in Iqra. Each book has an editable project, a reading position and any current downloads. You can keep extra EPUB or KEPUB copies in a folder you choose.

## Choose an ebook folder

1. Open **Settings** at the top of the library. On a small screen look for the sliders icon.
2. On macOS, use **Choose folder**. You can also enter the full path to an existing folder on the computer running Iqra, such as `~/Books`.
3. Choose **EPUB**, **KEPUB** or **Both**. Leave **Save automatically** checked to copy future conversions and exports. Only formats you actually export are available to copy.
4. To include books already on your shelf, check **Save existing books too**. The count shows how many have matching downloads. This option and automatic saving skip built-in samples.
5. Select **Save settings**. Choosing a folder and closing the dialog without saving leaves the previous setting in place.

![Settings with an example destination, EPUB selected and two existing books included](ebook-folder.png)

For one book, use **… → Ebook folder → Save to folder**. This also works for a generated sample. In the studio, use **Export book** to save a copy or choose a location. The regular download links still use your browser’s download preferences.

Iqra copies the checked ebook files. Your PDF, manual edits, notebook and earlier editions stay in the local project. A folder copy can be read independently and does not contain your private notebook. To move an editable project, use [Back up](LIBRARY_TOOLS.md#storage--backups). A destination that syncs to a cloud account or shared drive follows that folder’s sharing settings.

## Find your next read

- Select **Read** to enter focus mode. Use **Exit focus** or Escape to return to the studio. Selecting the book cover opens the studio directly.
- **Continue reading** opens your most recent book in Reading. The progress bar shows the approximate position in the PDF. Iqra uses the saved passage or illustrated sheet to resume. Sort by **Last read** to see recent books first.
- Select **Organize** or the tag beside Read. Set **Want to read**, **Reading** or **Finished**. With **Automatic**, opening focus mode or turning a page places that book in Reading. A conversion preview by itself leaves it unread. Pick Finished yourself when you are done.
- In **Organize book**, type the name of a collection and choose **Add**. You can also select several existing collections. **Save changes** keeps your choices without re-exporting. Removing the final book from a collection removes that name from the filter.
- Search by title, author, filename or collection. Combine that search with Favorites, a reading status and a collection. **Clear filters** restores the current shelf.
- Choose **Minimize converter** beside the moon or sun to give the shelf more space. You can still drop PDFs on the compact bar or choose a file.

![Compact converter with a continue-reading shortcut, filters and four illustrated sample books](compact-library.png)

Collections and manual reading status stay with the local project across restarts and rebuilds. Your reading place, activity, favorites and display choices belong to this browser. Clearing site data removes those browser preferences. Iqra does not scan the destination for books or import changes made to a saved copy.

## Keep earlier copies safe

| Situation | What to expect |
| --- | --- |
| Saving the same download again | Iqra reuses the matching file when its bytes are identical. |
| A different file already has that name | The next copy gets a number such as `Title (2).epub`. An older edition remains available. |
| The drive is unplugged or full | The project and its checked downloads stay in Iqra. Reconnect the drive or free space, then retry **Save to folder**. |
| A folder changes during conversion | The existing job cannot redirect itself to a different destination. Check the new location and save that book manually. |
| Only some books are copied | The dialog lists the affected titles. Successful copies remain available. Retry the selection or save individual books. |
| Changing folders or moving an existing shelf | Choose the new destination and opt into copying existing books. Files in the previous folder stay there. |
| Stopping automatic copies | Uncheck **Save automatically** to keep the folder available for manual saves. **Disconnect folder** followed by **Save settings** forgets the destination. |
| Deleting a project | This removes its editable data and notebook from Iqra. Copies already saved to the separate folder stay in place. |
