prompt_id: 95d039a9-fe87-47b4-a23d-9fc0429e10ba | version: 1 | type: level-1
ingested_at: 2026-12-05T16:39:30.765951Z
## **Project design**

## **1\. Home**

* Spartan design for the home page  
* Logo in the middle and a menu at the top reminiscent of the Pearl Jam website (https\://pearljam.com/).  
  * Logo should be prominently displayed centered in the screen, with the menu bar on the top of the screen. Background color should be black by default, but editable in an admin interface, and stored as a site option.  
  * The line items for the menu bar should be gray and subtle until the bar is hovered over, at which point, they should become white and interactive, perhaps a bit larger in size.  
* The logo should be a site option, and be selectable from the public folder.  
  * Unless otherwise mentioned, site options are a .json file or .yml accessible from private file storage on the server. Not a database table.  
  * Site options are loaded, along with the json or yml file containing the data fields for a given page. Once loaded, these will be used to control the layout and content of the website.  
* There should be an admin interface for uploading site logos, and rearranging site pages.  
  * This interface should be located at /admin/home, and as with all admin pages, should only be accessible when a user is logged in.  
  * This should be handled by a drag/drop interface listing all the menu items in order, with an “inactive” box that removes the items from public display.  
  * This should not remove the pages from accessibility, but merely remove their link on the splash page.

## **2\. About**

* Unless otherwise indicated, every page has an admin shadow page for editing content. The data for each page should be saved in a .json or .yml file on the private server, and be accessible for editing only by the application.  
  * This means that the “/about” page or route will be editable by the “/admin/about” page. This page should have the specified fields for the given page, and be accessible via a menu once the user with admin credentials is logged in.  
  * Unless otherwise indicated, each admin page has a corresponding .json or .yml file that stores all site options and data. This file should be edited whenever site options are changed on the corresponding /admin/\<page\>.  
* Short biography center on About page.  
  * Biography should be a field in the admin/about page. (Textarea / str)  
* “More” link at bottom to expand to full biography  
  * The full biography should be the biography field in the admin/about page. It should just be truncated to the first x number of characters. This number should be a global site option stored in a json file with the rest of the site options, and editable in the /admin/options page with the name “Preview length”/. By default, this should be set to 150 (int) characters.  
* Embedded About video at top of short biography  
  * Video element with full controls.  
  * Biography video should be the “Biography Video” field in the admin/about page.  
  * Unless otherwise specified, all video fields are stored as valid external urls, either to video hosting platforms, or to our public servers. Whenever video selection is part of a field in an admin section, the interface should be an editable field that you can copy/paste a link into, but also a button that can be clicked that triggers a popup modal showing the contents of a specified, public-facing file server server. The option to select / preview a video should be present in the modal, as well as a button to “upload video” to the interface.  
  * The pathway to the file server needs to be part of the configuration when the technology stack for the site is decided upon. For now, assume a flask app running off an aws lambda function, with private and public s3 buckets to hold sensitive and public files respectively.  
* Artist photographs down left side of screen. Click on to enlarge to full size.  
  * Artist photos are stored in the public storage, and there needs to be an interface available through admin/about that allows a selection of these photo urls to be selected and arranged.  
  * I would like the interface to be draggable/droppable, as well as having several options for how the photos are displayed.  
  * There should be a dropdown field controlling the display layout on the about page titled “Layout”, which should have the options “Photo Stack” (vertical column of photos), “Photo Stack with Text” (vertical column of photos with column of descriptive text cards to the right of it),  “Grid” (ordered grid with left-to-right, top-to-bottom layout. When clicked, the Grid image opens a modal that displays the descriptive text associated with it), and “Flip Grid” (a grid where the image flips around in an animated fashion when clicked, displaying the descriptive text on the back of the card, and then can be clicked again to display the larger version of the photo).  
  * Another dropdown field should be titled “Order”, and have the options “Sequential” and “Random”. If “Sequential” is selected, then images are displayed in the order they are arranged. If “Random” is selected, then the photos are displayed in a random order.  
  * The order of the photos on the /admin/about page is saved in the .json or .yml file associated with that page. The order needs to be preserved, so use a list of objects to represent the list. Unless otherwise specified, all video display interfaces across the application use this architecture, only storing their variables in their respective data files.  
* Downloadable press kit \- link at top to separate press kit page  
  * Press kits should come in public and private kits. Available at /press and /press/advance endpoints respectively.  
  * There should be functionality supporting multiple press kits. Ideally, a press kit should be defined as a named JSON object specifying a section title, with a list of links to media resources, text blobs, and other variables The template of the press kit might evolve or change, so the actual structure of the object should be kept arbitrary, and the /press and /press/advance pages should search for and use the variables they expect to find, defaulting to nothing if sections are missing or empty.  
  * Kits should have a truncated, unique id of 6-8 random hexadecimal numbers called a “kit id”. This is used as the property of the object containing the data for the press kits, and should be the primary way the kit is retrieved.  
  * Press kits should be creatable / editable via a table interface in /admin/press, which should have two tables–one for regular press kits, and one for normal press kits. These should display the name, date created, status, and url of the press kit.   
  * By default, the most recent press kit should be displayed, but each press kit has a set of display properties in addition to the content properties, which are listed later. These display properties are as follows:  
    * Display Publicly (boolean, if true, this press kit is eligible to be displayed publicly in a list of previous press kits. Without this true, a press kit is considered hidden from display)  
    * Set as Current Kit (boolean, if true, then this press kit is set to the default kit to be displayed when the user visits the /press or /press/advance  endpoints.  
    * Previous kits can be accessed by adding a GET parameter with the following format:  “k=\<kit id\>”  
  * The public kit should be publicly accessible, and publicly displayed, and have the following pieces of content:  
    * Short and long biography (textareas)  
    * Approved promotional photographs (image selector interface/stored as list of image url/description pairs)  
    * RHL Project logos (image selector interface/stored as list of image url/description pairs)  
    * Released music (audio selector interface/selects songs from songs.json)  
    * Public videos (video selector interface/stored as list of stream url / video file url links / description pairs)  
    * Press quotations (From press quotation .json file, which should be consist of a list of objects containing quote id (6-8 character random, unique hexadecimal string), date (timestamp), quote (string), speaker name (string), publication name (string), publication (object containing necessary publication metadata), and any other notes or contextual information necessary that should be attached to the quote.  
      * Quotations should be selected from a table, which selected versions appear below.  
      * There should be an optional “Display all quotes” boolean switch above the table that prevents the interface from allowing adding quotes.  
      * Once a quote is added to the list of displayed quotes, its quote id is saved to the .json file, and should be grayed out on the table as optional to add.  
      * The quotes on the table should have an “Add Quote” button in the right of the table row.  
    * Public performance history  
      * Performance history is derived from the events.json file in the private s3 bucket. This file is edited directly on the /admin/calendar page, and contains all events, past and future. If the event is type “performance”, and in the past, then it is automatically added to public performance history, unless the property “exclude\_from\_press\_kits” is set to true in the object (default is false), in which case, the performance isn’t included in the performance history.  
    * Booking/press email/contact form  
      * This is a standard contact form that targets an email that is listed as one of the following options on the /admin/options page.  
        * Booking email  
        * Press email  
        * Support email (technical support email that handles problems with operating the website).  
    * Social and streaming links  
      * Derive from options in the admin/options for social media accounts. There should be options on /admin/options for pasting every social media link, as well as some means of evaluating whether or not they are legitimate.  
    * Basic downloadable PDF  
      * Simple file upload that is saved to the press kit as the “downloadable\_pdf” property. Must be a publicly accessible url, and the interface for selecting it is a file selector next to a text input into which you can paste a url. When clicked, the file selector shows you a modal with the files in a specified s3 bucket/public server.  
  * The private kit should be protected by a signed URL.  
  * A signed url can be copy/pasted from the /admin/press/advance page, by clicking on a button on the press kit table there.  
  * Keys for the press kit should be saved in the press\_keys.json, which should be consulted whenever a private kit is accessed. Keys should be a 6-8 character unique hexadecimal string, similar to the ids used elsewhere in this application. The press keys are saved as an id and an expiry. When a key is used, it must be found in this file, AND the expiry date must still be in the future. There should be a default key without an expiry that can be used to create links that never expire.  
  * The private kits should include the following pieces of content:  
    * Unreleased music (audio selector interface/selects songs from songs.json–only songs with the flag “is\_public” set to false should be eligible to be loaded.)  
    * Embargoed announcements  
      * This should be loaded from the json file announcements.json, which contains a list of announcement objects consisting of properties:   
        * “content” (str),   
        * “dates” (list of two timestamp representing the release date \[0\] and the end date \[1\] of the announcement. The end date may be omitted for an immortal announcement)  
        * “context” (object containing metadata identifying where the announcement is to appear. Should be a type property identifying whether this is a site announcement or a press announcement, a “page” to identify which endpoint it should appear on, and a “content” to hold the actual announcement).  
      * Announcements.json can be edited via an interface in /admin/messaging (which is the admin page for the Messaging/Contact feature references below.)  
    * Private preview videos  
      * (video selector interface/stored as list of stream url / video file url links / description pairs)  
    * Venue contracts  
      * Contracts can be uploaded to secure storage on the admin/contract page, and viewed only by accounts with admin access.  
      * Contracts are not displayed in the private press kit, they are negotiated through the booking email.  
      * Contracts should be stored from contracts.json, which only holds links to private file server / s3 bucket urls.  
      * Contract files are uploaded via the admin/legal interface, which will be detailed below.  
      * Contract files may be viewed after an admin account requests a presigned url, which is sent to the user’s email address, with a TTL of 5 minutes. After which, that link is deactivated.  
      * Following the link allows the admin to view the requested document in the browser.  
    * Hospitality rider containing sensitive details  
      * Hospitality riders can be attached to venue contracts, and are stored separately. Venue contract objehcts have a property for hospitality riders, which are privately stored documents that can also be edited on the admin/contract page interface (where they are textareas.  
      * Hospitality riders are saved to a private S3 bucket, and can be accessed only when being edited on the admin/contract page.  
      * They are stored in contract.json as type: rider  
    * Private telephone numbers  
      * Private contact numbers should be saved in “contacts.json” in the private s3 bucket/file server. I want this file to be a list of objects that contain a name, a phone number, email, etc. I want to capture enough fields to be able to allow contacts to download a vcard with the relevant information.  
      * Contacts in contact.json should have a reference id (6-8 hexadecimal characters, unique within the scope of contacts).  
      * Only the name and phone number should be used for the private phone numbers used in private press kits.

    * Travel information  
    * Detailed technical or production documents  
    * Assets licensed only for a particular campaign  
    * Advance downloads intended for selected reviewers  
* Booking/press contact in press kit  
* Contact us form

## **3\. Music Catalog**

* The endpoints for this feature are /music for the public facing interface, and /admin/music for the admin section.  
* Album-cover grid: Album cover on left with album information and links to right of each album. The only thing on the music page are the album ‘modules’. Everything else is contained within each album module. Including the following:  
  * Track list: beside each track are links for “Listen” “videos” “lyrics & tab” “about” “buy” “download”  
  * Listen: link to external song location.  
  * Video: drop down with each video available of this song, linked to YT  
  * Lyrics and tab: Pops up a page with the lyrics and tab for the song.  
  * About: Pops up liner notes and backstory text file  
  * Buy: Links to shopify store  
  * Download: starts download of .mp3 file to user’s machine.  
* Album modules are derived from albums.json, which lives in the protected S3 bucket / file server, and is loaded and used by the flask app in the lambda function.  
* All album data is stored as a set of json objects in an object. The property of each object is an album id (6-8 character unique hexadecimal string). The value is an object containing the album’s information–including album name (string), song list (list of song ids).  
* There are four types of data structures that are created / controlled / edited on the admin/music page. These are song (songs.json), recording (recordings.json), recording-audio (recordingAudioFile.json), album/release (albums.json), and track (tracks.json).  
* These files act like limited database tables, keeping a list of JSON objects, which are read and processed when data is loaded within the app. These are not to be made into database tables unless a migration is explicitly asked for. These fields are, however, designed to be a fully realized schema for each datatype, and should be referenced as such in a migration script that should be available for use, but only used if the user  
* The following schema is to be parsed as follows: \<field name\> (\<field type\>, \<html5 form used in interface\>, \<html5 form label/placeholder\>, \<field explanation/purpose\>, \<true\|false required field?\> \<true\|false put this field in the interface initially?\> \<default value auto \| null \| other value\>)  
* Note, if the field is not put in the interface initially, it means that these fields and the underlying functionality are earmarked for a future version of the software, and should be omitted until instructions are explicitly issued to implement them.  
  * So they should appear in a “future implementations.md” prompt file, but not be included as action items in any “\<feature\>-[tasks.md](http://tasks.md)” document.  
* Fields with a type “nullable string” may be left empty, or omitted entirely (in JSON objects and cassandra and dynamodb databases).  
* Fields with a type of “file/asset picker” feature a “load” button which lists pre-uploaded files from a specific public s3 or file server directory. They also have a “upload” button, which opens a file selector that uploads a specific filetype to a specific public s3 bucket or file server directory. Finally, there is a text input field that the user can copy/paste a string into. When the load or upload buttons are used, they return a url to the publicly accessible resource, which is the value ultimately stored in the fields associated with these types of fields.  
* There are multiple types of file/asset pickers, based on the type of file being uploaded. They are referenced by name in the field definitions, and are as follows:  
  * Audio file/asset picker \= uploads mp3, WAV, or FLAC files to the /media/audio directory of the public s3 bucket or file server.  
  * Video file/asset picker \= uploads mp4 file to the /media/video/ directory of the public s3 bucket or file server.  
  * Image file/asset picker \= uploads jpg, png, svg, gif, or webp file to the /media/image/ directory of the public s3 bucket or file server. When uploaded, an image file has a thumbnail image automatically generated of it, and saved in /media/image/thumbnail/ directory of the public s3 bucket or file server.  
* For automatic values–uuids are generated randomly, strings are empty strings (“”), nullable fields have no value or are omitted, integers default to 0, timestamps default to the current date, booleans default to false, and enums default to the first value in the enum, and the default value of any file/asset picker is null. Canonical urls default to a “\<SITE URL\>/music/\<song id\>” format. When a software version is a field, the version of a saved object is saved with the current value of the “software\_version” from the site options, which are stored in options.json, and not editable from any interface. If a field type is a “\<object\> reference id” of any type, that is a reference to another extant object in a separate file. The value of \<object\> will match an existing table / JSON file, and the object needs to exist in that file in orde  
* In a JSON file, null fields are simply omitted from the final object. The assumption is that the object is behaving the way a cassandra database would, and so the pattern should be to omit the key, rather than have an empty field.  
* The schema for the song table is as follows:  
  * `id` (UUID string, hidden/readonly, “Song ID,” system-generated permanent identifier, true, false, auto).  
  * `title` (string, text, “Song title,” official composition title, true, true, null).  
  * `subtitle` (nullable string, text, “Subtitle or parenthetical title,” optional secondary title, false, true, null).  
  * `slug` (unique string, text, “URL slug,” human-readable URL identifier such as `desert-sky`, false, true, auto).  
  * `status` (enum, select, “Status,” workflow state: draft, private, scheduled, published, or archived, true, true, draft).  
  * `shortDescription` (nullable string, textarea, “Short catalog description,” concise summary for cards and search results, false, true, null).  
  * `description` (nullable rich text, custom rich-text editor, “Song description,” full public description, false, true, null).  
  * `storyBehindSong` (nullable rich text, custom rich-text editor, “Story behind the song,” artist commentary and background, false, true, null).  
  * `featuredImageId` (nullable string, image file/asset picker, “Featured image,” song-specific catalog or sharing image, true, true, null).  
  * `genreIds` (array of tag references, custom multiselect, “Genres,” musical genres associated with the composition, false, false, null).  
  * `moodIds` (array of tag references, custom multiselect, “Moods,” emotional or atmospheric classifications, false, false, null).  
  * `themeIds` (array of tag references, custom multiselect, “Themes,” subjects and lyrical themes, false, false, null).  
  * `explicit` (boolean, checkbox, “Contains explicit content,” identifies explicit lyrics or subject matter, false, true, false).  
  * `featured` (boolean, checkbox, “Feature this song,” permits promotional placement on the home or catalog page, false, true, false).  
  * `writerIds` (array of contributor references, custom relationship multiselect, “Songwriters and composers,” connects credited writers to the composition, false, false, null).  
  * `publisherIds` (array of organization references, custom relationship multiselect, “Publishers,” connects publishing administrators or companies, false, true, null).  
  * `writerSplits` (array of split objects, custom percentage-table editor, “Songwriting ownership splits,” records writer, publisher, and ownership percentages, false, false, null).  
  * `copyrightYear` (nullable integer, number, “Composition copyright year,” year associated with the composition copyright, true, true, auto).  
  * `copyrightNotice` (nullable string, text, “Composition copyright notice,” complete copyright notice for display or metadata, true, true, ”`© {copyrightYear} RHL Project. All rights reserved.`”).  
  * `iswc` (nullable string, text, “ISWC,” international identifier for the musical composition, false, false, null).  
  * `performingRightsOrganization` (nullable enum/string, select, “Performing-rights organization,” ASCAP, BMI, SESAC, or another PRO, false, false, null).  
  * `workRegistrationNumber` (nullable string, text, “Work registration number,” private PRO or publisher registration identifier, false, false, null).  
  * `defaultKey` (nullable string, select, “Original/default key,” musical key used for chords and transposition, false, false, null).  
  * `tempoBpm` (nullable decimal, number, “Tempo in BPM,” approximate composition tempo, false, false, null).  
  * `timeSignature` (nullable string, text, “Time signature,” meter such as `4/4` or `6/8, false, false, null`).  
  * `durationEstimateSeconds` (nullable integer, number, “Estimated duration in seconds,” approximate duration when no particular recording is intended, false, false, null).  
  * `lyrics` (nullable structured rich text, wysiwyg rich text editor, “Lyrics, ”Rich text lyrics editor.”, false, true, null).  
  * `lyricsVisibility` (enum, select, “Who can view the lyrics?” public, member-only, press-only, private, or unavailable, false, false, public).  
  * `lyricsCopyrightNotice` (nullable string, text, “Lyrics copyright notice,” rights notice displayed with the lyrics, false, false, null).  
  * `chords` (nullable structured text, custom chord-and-lyrics editor, “Lyrics and chords,” chord symbols positioned relative to lyric lines, false, false, null).  
  * `defaultChordKey` (nullable string, select, “Published chord-sheet key,” starting key for the displayed chord arrangement, false, false, null).  
  * `chordTranspositionEnabled` (boolean, checkbox, “Allow chord transposition,” enables visitor-controlled chord transposition, false, false, null).  
  * `tablatureAssetIds` (array of asset references, file/asset picker, “Tablature files,” downloadable guitar, bass, or other tablature, false, false, null).  
  * `sheetMusicAssetIds` (array of asset references, file/asset picker, “Sheet music,” downloadable PDF, MusicXML, or notation files, false, false, null).  
  * `relatedSongIds` (array of song urls, custom relationship multiselect, “Related songs,” connects reprises, sequels, alternate compositions, or thematically related songs, false, false, null).  
  * `videoIds` (array of video urls, custom relationship multiselect, “Related videos,” connects music, lyric, live, and instructional videos, false, true, null).  
  * `accessLevel` (enum, select, “Song access,” public, free member, paid member, press, or administrator, false, true, public),  
  * `publishedAt` (nullable timestamp, datetime-local, “Publish date and time,” schedules when the song page becomes visible, false, true, auto).  
  * `seoTitle` (nullable string, text, “Search title,” optional search-engine title override, false, false, null).  
  * `seoDescription` (nullable string, textarea, “Search description,” search-result and social summary, false, false, null).  
  * `socialImageId` (nullable asset reference, image file/asset picker, “Social-sharing image,” image displayed when the song page is shared, null).  
  * `canonicalUrl` (nullable URL string, url, “Canonical URL,” identifies another URL as the authoritative version, false, true, auto).  
  * `createdAt` (timestamp, readonly, “Created,” system-recorded creation time, false, false, auto).  
  * `updatedAt` (timestamp, readonly, “Last updated,” system-recorded modification time, false, false, auto).  
  * `softwareVersion` (float, text, “Software Version”, system recorded software version. Retrieved from site options., false, false, auto)

* The schema for the recording table is as follows:  
  * `id` (UUID string, hidden/readonly, “Recording ID,” system-generated permanent identifier, true, false, auto).  
  * `songId` (song reference id, custom searchable select, “Underlying song,” connects the recording to its composition, true, true, auto).  
  * `versionTitle` (string, text, “Version name,” identifies studio, live, acoustic, demo, remix, remaster, or another version, false, true, null).  
  * `recordingType` (enum, select, “Recording type,” studio, live, demo, acoustic, remix, instrumental, rehearsal, or alternate take, true, true, demo).  
  * `status` (enum, select, “Status,” draft, private, scheduled, published, or archived, true, true, private).  
  * `description` (nullable rich text, custom rich-text editor, “Recording notes,” explains what distinguishes this recording, false, true, null).  
  * `recordedAt` (nullable date, date, “Recording date,” date on which the performance was recorded, false, true, auto).  
  * `recordingLocationId` (nullable venue/studio reference id, custom searchable select, “Recording location,” associated studio, venue, or other location, false, false, null).  
  * `recordingLocationText` (nullable string, text, “Location details,” free-form location when no reusable location record exists, ).  
  * `durationMilliseconds` (nullable integer, number, “Duration,” exact playing time, normally extracted from the master file).  
  * `isrc` (nullable string, text, “ISRC,” international identifier for this particular recording).  
  * `recordingCopyrightYear` (nullable integer, number, “Sound-recording copyright year,” year associated with the phonographic copyright).  
  * `recordingCopyrightNotice` (nullable string, text, “Sound-recording copyright notice,” complete ℗ notice).  
  * `performerCredits` (array of credit objects, custom credit-table editor, “Performers,” performers, instruments, vocals, and other roles).  
  * `producerCredits` (array of credit objects, custom credit-table editor, “Producers,” production contributors and their roles).  
  * `engineeringCredits` (array of credit objects, custom credit-table editor, “Recording, mixing, and mastering,” engineers and their responsibilities).  
  * `additionalCredits` (array of credit objects, custom credit-table editor, “Additional recording credits,” other recording-specific contributors).  
  * `masterAudioAssetId` (private asset reference, file/asset picker, “Original master,” authoritative lossless master file).  
  * `audioFiles` (array of audio-file objects, custom audio-format table, “Playable and downloadable files,” MP3, FLAC, WAV, AAC, Opus, and other derivatives).  
  * `previewAudioAssetId` (nullable asset reference, file/asset picker, “Preview audio,” separately prepared promotional excerpt when required).  
  * `previewStartMilliseconds` (nullable integer, number, “Preview start time,” starting position when generating a preview from the recording).  
  * `previewDurationMilliseconds` (nullable integer, number, “Preview length,” permitted length of the generated preview).  
  * `waveformDataAssetId` (nullable asset reference, file/asset picker or generated readonly field, “Waveform data,” precomputed data used to draw the player waveform).  
  * `timedLyricsAssetId` (nullable asset reference, file/asset picker, “Synchronized lyrics,” LRC, WebVTT, JSON, or another timed-lyrics source).  
  * `streamingEnabled` (boolean, checkbox, “Allow website streaming,” controls playback through the website player).  
  * `downloadPolicy` (enum, select, “Download availability,” unavailable, public, purchase-required, free-member, paid-member, press, or administrator).  
  * `availableAt` (nullable timestamp, datetime-local, “Available date and time,” controls when playback or downloads begin).  
  * `embargoUntil` (nullable timestamp, datetime-local, “Embargo expiration,” prohibits public use before the specified time).  
  * `accessLevel` (enum, select, “Recording access,” public, free member, paid member, press, or administrator).  
  * `featured` (boolean, checkbox, “Feature this recording,” permits prominent player or promotional placement).  
  * `createdAt` (timestamp, readonly, “Created,” system-recorded creation time, false, false, auto).  
  * `updatedAt` (timestamp, readonly, “Last updated,” system-recorded modification time, false, false, auto).  
  * `softwareVersion` (float, text, “Software Version”, system recorded software version. Retrieved from site options., false, false, auto)  
* The schema for the recordingAudioFIle table is as follows:  
  * `id` (UUID string, hidden/readonly, “Audio-file ID,” system-generated identifier).  
  * `assetId` (asset reference, file/asset picker, “Audio file,” stored media asset).  
  * `format` (enum, select, “Format,” MP3, FLAC, WAV).  
  * `codec` (string/enum, select, “Codec,” precise codec used to encode the media).  
  * `mimeType` (string, readonly or text, “MIME type,” browser and server media-type identifier).  
  * `bitrateKbps` (nullable integer, number, “Bitrate in kbps,” lossy encoding bitrate).  
  * `sampleRateHz` (nullable integer, number, “Sample rate in Hz,” such as 44100 or 48000).  
  * `bitDepth` (nullable integer, number, “Bit depth,” such as 16-bit or 24-bit).  
  * `channelCount` (nullable integer, number, “Audio channels,” mono, stereo, or multichannel count).  
  * `fileSizeBytes` (integer, readonly, “File size,” size calculated from the uploaded file).  
  * `checksum` (string, readonly, “File checksum,” integrity and duplicate-detection value).  
  * `downloadFilename` (string, text, “Download filename,” visitor-facing filename).  
  * `streamingAllowed` (boolean, checkbox, “Use for streaming,” permits the player to request this derivative).  
  * `downloadAllowed` (boolean, checkbox, “Allow downloads,” permits authorized users to download the file).  
  * `sortOrder` (integer, number, “Format order,” controls how format choices are displayed).

  ## **Album/Release**

* `id` (UUID string, hidden/readonly, “Release ID,” system-generated permanent identifier).  
* `title` (string, text, “Release title,” official title of the album, EP, single, or other release).  
* `subtitle` (nullable string, text, “Subtitle or edition,” optional secondary title).  
* `slug` (unique string, text, “URL slug,” human-readable catalog URL identifier).  
* `releaseType` (enum, select, “Release type,” album, EP, single, compilation, live album, soundtrack, or other).  
* `editionName` (nullable string, text, “Edition name,” deluxe, anniversary, remastered, expanded, or another edition).  
* `status` (enum, select, “Status,” draft, private, scheduled, published, or archived).  
* `featured` (boolean, checkbox, “Feature this release,” enables prominent catalog or home-page placement).  
* `shortDescription` (nullable string, textarea, “Short catalog description,” brief summary used on release cards).  
* `description` (nullable rich text, custom rich-text editor, “Release description,” complete public description).  
* `linerNotes` (nullable rich text, custom rich-text editor, “Liner notes,” long-form notes accompanying the release).  
* `releaseDate` (nullable date, date, “Original release date,” official release date).  
* `announcementAt` (nullable timestamp, datetime-local, “Announcement date and time,” schedules public announcement).  
* `presaleAt` (nullable timestamp, datetime-local, “Presale opening,” date and time purchasing becomes available).  
* `publicAt` (nullable timestamp, datetime-local, “Catalog publication,” date and time the public release page appears).  
* `memberAccessAt` (nullable timestamp, datetime-local, “Member early access,” date and time members receive access).  
* `pressAccessAt` (nullable timestamp, datetime-local, “Press access,” date and time authorized press users receive access).  
* `embargoUntil` (nullable timestamp, datetime-local, “Press embargo,” earliest permitted publication time).  
* `originalReleaseId` (nullable release reference, custom searchable select, “Original release,” connects a reissue, remaster, or deluxe edition to its original release).  
* `labelId` (nullable organization reference, custom searchable select, “Record label,” associated label or self-release entity).  
* `catalogNumber` (nullable string, text, “Catalog number,” label or internal release identifier).  
* `upcEan` (nullable string, text, “UPC/EAN,” product barcode identifier).  
* `territories` (array of country/region codes, custom multiselect, “Available territories,” geographic release availability).  
* `primaryLanguage` (nullable language code, select, “Primary language,” principal language of the release).  
* `copyrightYear` (nullable integer, number, “Copyright year,” year associated with the release artwork and written material).  
* `copyrightNotice` (nullable string, text, “Release copyright notice,” complete © notice).  
* `phonographicCopyrightYear` (nullable integer, number, “Sound-recording copyright year,” year associated with the master recordings).  
* `phonographicCopyrightNotice` (nullable string, text, “Sound-recording copyright notice,” complete ℗ notice).  
* `frontArtworkAssetId` (asset reference, file/asset picker, “Front-cover artwork,” primary square release cover).  
* `backArtworkAssetId` (nullable asset reference, file/asset picker, “Back-cover artwork,” optional physical-release back cover).  
* `galleryAssetIds` (array of asset references, custom asset gallery, “Additional release artwork,” booklet pages, alternate covers, and campaign images).  
* `releaseLogoAssetId` (nullable asset reference, file/asset picker, “Release-specific RHL logo,” project logo containing album-specific imagery).  
* `themeId` (nullable theme reference, custom theme selector, “Release visual theme,” colors, background imagery, and visual presentation associated with the release).  
* `genreIds` (array of tag references, custom multiselect, “Genres,” genres associated with the release).  
* `moodIds` (array of tag references, custom multiselect, “Moods,” emotional or atmospheric classifications).  
* `primaryArtistIds` (array of artist references, custom relationship multiselect, “Primary artists,” principal credited performers).  
* `featuredArtistIds` (array of artist references, custom relationship multiselect, “Featured artists,” release-level guest artists).  
* `releaseCredits` (array of credit objects, custom credit-table editor, “Release credits,” producers, engineers, musicians, designers, photographers, and other contributors).  
* `acknowledgments` (nullable rich text, custom rich-text editor, “Acknowledgments,” dedications and thank-you notes).  
* `trackIds` (ordered array of track references, custom sortable track-list editor, “Track listing,” ordered tracks included on the release).  
* `featuredVideoId` (nullable video reference, custom searchable select, “Featured video,” principal release trailer or music video).  
* `videoIds` (array of video references, custom relationship multiselect, “Related videos,” additional release videos).  
* `bandcampUrl` (nullable URL string, url, “Bandcamp URL,” embedded player and digital-purchase destination).  
* `presaveUrl` (nullable URL string, url, “Presave URL,” prerelease streaming-service campaign).  
* `streamingLinks` (array of platform-link objects, custom platform-link editor, “Listen on streaming services,” Spotify, Apple Music, YouTube Music, and similar destinations).  
* `shopifyProductIds` (array of external product references, custom Shopify product picker, “Related store products,” CDs, vinyl, bundles, and release merchandise).  
* `physicalFormats` (array of format objects, custom repeatable form, “Physical formats,” CD, vinyl, cassette, and edition information).  
* `downloadBundleIds` (array of download-bundle references, custom relationship multiselect, “Download packages,” authorized MP3, FLAC, WAV, booklet, and bonus packages).  
* `pressCampaignId` (nullable press-campaign reference, custom searchable select, “Press campaign,” associated private advance-release campaign).  
* `campaignAssetIds` (array of licensed asset references, custom asset picker, “Campaign assets,” promotional files approved for this release).  
* `accessLevel` (enum, select, “Release-page access,” public, free member, paid member, press, or administrator).  
* `seoTitle` (nullable string, text, “Search title,” optional search-engine title override).  
* `seoDescription` (nullable string, textarea, “Search description,” search-result and link-preview summary).  
* `socialImageId` (nullable asset reference, file/asset picker, “Social-sharing image,” image displayed when the release is shared).  
* `canonicalUrl` (nullable URL string, url, “Canonical URL,” identifies another authoritative URL when required).  
* `createdAt` (timestamp, readonly, “Created,” system-recorded creation time, false, false, auto).  
* `updatedAt` (timestamp, readonly, “Last updated,” system-recorded modification time, false, false, auto).  
* `softwareVersion` (float, text, “Software Version”, system recorded software version. Retrieved from site options., false, false, auto)

  ### **Streaming-link subobject**

* `platform` (enum/string, select, “Streaming platform,” Spotify, Apple Music, YouTube Music, Amazon Music, Tidal, or another service).  
* `url` (URL string, url, “Release URL,” direct destination on the selected platform).  
* `territory` (nullable country/region code, select, “Territory,” limits the link to a geographic market).  
* `sortOrder` (integer, number, “Display order,” controls platform-button order).

  ### **Physical-format subobject**

* `format` (enum, select, “Physical format,” CD, vinyl, cassette, or another format).  
* `editionName` (nullable string, text, “Edition name,” standard, colored vinyl, signed, limited, or another edition).  
* `configuration` (nullable string, text, “Format details,” such as double LP, 180-gram vinyl, or digipak CD).  
* `releaseDate` (nullable date, date, “Format release date,” availability date for this physical edition).  
* `shopifyProductId` (nullable external reference, custom Shopify product picker, “Shopify product,” corresponding purchasable product).  
* `limitedQuantity` (nullable integer, number, “Edition quantity,” announced production quantity).  
* `notes` (nullable text, textarea, “Format notes,” packaging and edition details).

  ## **Track**

A Track represents one recording’s position on one release. It should not duplicate the composition or recording data.

* `id` (UUID string, hidden/readonly, “Track ID,” system-generated permanent identifier).  
* `releaseId` (release reference, custom searchable select, “Release,” album, EP, single, or compilation containing the track).  
* `recordingId` (recording reference, custom searchable select, “Recording,” specific recorded performance used for this track).  
* `discNumber` (integer, number, “Disc or volume number,” disc position for multidisc releases; normally defaults to `1`).  
* `trackNumber` (integer, number, “Track number,” position within the disc or release).  
* `sideDesignation` (nullable string/enum, select, “Vinyl side,” side A, B, C, D, or another physical-media designation).  
* `sideTrackNumber` (nullable integer, number, “Position on side,” physical track position on the selected vinyl or cassette side).  
* `displayTitle` (nullable string, text, “Release-specific track title,” overrides the song title only within this release).  
* `displaySubtitle` (nullable string, text, “Track subtitle,” release-specific subtitle or version notation).  
* `displayArtistText` (nullable string, text, “Displayed artist credit,” formatted artist line such as `RHL Project feat. Guest Name`).  
* `featuredArtistIds` (array of artist references, custom relationship multiselect, “Featured artists,” structured guest-artist relationships for this track).  
* `isBonusTrack` (boolean, checkbox, “Bonus track,” identifies content outside the standard sequence).  
* `isHiddenTrack` (boolean, checkbox, “Hidden track,” identifies intentionally undisclosed or delayed content).  
* `isFocusTrack` (boolean, checkbox, “Featured/focus track,” marks a song promoted within the release).  
* `isPreviouslyReleased` (boolean, checkbox, “Previously released,” indicates that the recording appeared before this release).  
* `trackNotes` (nullable rich text, custom rich-text editor, “Track notes,” release-specific commentary or liner notes).  
* `trackCredits` (array of credit objects, custom credit-table editor, “Track-specific credits,” contributors whose credits apply specifically to this release track).  
* `availableAt` (nullable timestamp, datetime-local, “Track availability,” supports staggered single releases or prerelease tracks).  
* `streamingEnabled` (boolean, checkbox, “Allow streaming on this release,” determines whether the recording can be played from this release page).  
* `downloadEnabled` (boolean, checkbox, “Allow individual download,” determines whether this track can be downloaded separately).  
* `previewOnly` (boolean, checkbox, “Preview only,” limits public playback to an excerpt).  
* `accessLevelOverride` (nullable enum, select, “Track access override,” inherits from release or overrides with public, member, press, or administrator access).  
* `externalTrackLinks` (array of platform-link objects, custom platform-link editor, “Track-specific streaming links,” direct links to this track rather than the entire release).  
* `shopifyProductId` (nullable external reference, custom Shopify product picker, “Track-related product,” rarely used; connects a separately sold track product if necessary).  
* `sortOrder` (integer, number/drag control, “Sequence,” internal ordering value maintained by the sortable track-list editor).  
* `createdAt` (timestamp, readonly, “Created,” system-recorded creation time, false, false, auto).  
* `updatedAt` (timestamp, readonly, “Last updated,” system-recorded modification time, false, false, auto).  
* `softwareVersion` (float, text, “Software Version”, system recorded software version. Retrieved from site options., false, false, auto)

* A “song” is a datatype that represents the data associated with a single piece of music, and is stored in songs.json in the private s3 bucket / file server.  
* By default, a song must have a valid link to a public-facing mp3 in the public S3 bucket/ file server, an optional link to a FLAC file, an optional link to a WAV file, a title, and a date. It may also have lyrics, a link to a transcript file (which is a .vtt file that can be used to display lyrics in time to the music, but also to create closed captions on any music videos/mp4s), a text description, an optional write date, an optional release date.  
* Songs are displayed in the /admin/music page below the album creation interface. For both interfaces, a searchable table should exist with the title “Albums” or “Songs” above them. Albums should appear before songs. Below the title should be a header row (or div) that contains, from left-to-right, a search bar (that searches titles), the numbers of new, unfinished, and completed songs (see below), and a button floated right that says “Create New Song(s)” or “Create New Album”, depending on the interface. When clicked, this button creates a single new album or song object, and loads a blank editing interface for the author to populate. This will be detailed below for both interfaces.  
* When “Create New Song(s)” is clicked, there should be a popup modal that allows a file selection to load a song. More than one song should be selectable/uploadable at once. When a SINGLE mp3 file is uploaded, the page should create the song file associated with that mp3, and immediately load the editing interface for that song object. If multiple mp3s are loaded at once, then create objects for all of them, reload the songs table, display a new songs modal.  
* The “new songs” modal is a popup that displays the information about all the songs just uploaded–it has a very simple interface:  
  * The text “\#\# songs uploaded, add titles to finish upload”.  
  * There is then a table of the recently uploaded mp3s with 4 columns–an incrementing row number, a “title” text input field, an audio element with the associated mp3 file url loaded and playable (so they can tell which song they’re talking about), and a button that reads “Save Song” (which is grayed out / deactivated until some title is added to the “title” field). Once a title is chosen, and the “Save Song” is clicked, the song is saved with a title, and the whole row is tinted green to indicate that that field is completed. The title can be changed and re-saved. The table rows reference actually existing song objects in songs.json.  
  * At the bottom of the “new songs” modal are two buttons, “Finish Songs Later”, and “Complete”. The “Complete” button is grayed out and deactivated until all the rows of the table have been finished (that is, each has a title, and has been saved). Once all the rows are saved, clicking “Complete” simply closes the modal. If “Finish Songs Later” is clicked, then the modal is dismissed along with the interface and functionality within. The same thing happens if the modal is dismissed in any other way, or if the page is reloaded. Unfinished songs are displayed as rows in the table along with all the others.  
* Below the songs table, there should be an area present when the editing interface is not present–a large div with the text “Drag/Drop songs to create multiple songs”. This should   
* Each row of both tables have a similar structure.  
  * The album table has columns for the name, creation date, number of songs, album status, and button with the text “Load Album”, which loads the data for this album row into the album editing interface. When there are no rows in this table, the text “No Albums found” is displayed centered in a div with enough padding to make the text easily visible.  
  * The song table has columns for the song title,  the date, status (uploaded, publishable, published–tied to the song flags described below), transcript status (titled “transcript” and indicated with a red circle or green circle), and lyrics status (titled “lyrics” and indicated with a red circle or green circle), and a button with the text “Load Song”, which loads the data for this song’s row into the song editing interface. When there are no rows in the songs table, the text “No Songs found” is displayed centered in a div with enough padding to make the text easily visible.  
* Song objects also have a set of flags–one being “is\_public” (false by default) which controls whether the song should be publicly available/downloadable. “Unreleased music” in private press kits should only display songs where “is\_public” is set to false. If set to true, then the mp3 is copied out of the private s3 bucket / file server, into the audio folder in the public s3 bucket / file server. Another flag should be “is\_publishable” which is set to false by default, and only changed when all the necessary fields are filled out). If “is\_publishable” is set to false, the song does not appear in any file loading interfaces, except for “unreleased music”. Another flag is “is\_new\_upload”, set to true by default. This flag exists to aide admins in identifying which songs have been worked on in the song editing table, and which have not. The count of “new songs” (is\_new\_upload=true), “Unfinished songs” (is\_publishable \= false), and “completed songs” (is\_public \= true” should be displayed at the top of the songs table.  
* The editing interface for songs is just a form tied to a single song. In addition to loading the song id into the interface to connect it to the object in songs.json (6-8 character hexadecimal characters, unique among the keys in song.json). It loads the following properties into form fields, with placeholders if fields are missing:   
  * The title (text input / placeholder \= “title of song”). This field is required.  
  * The mp3 file (file loader/uploader / text field combo that allows a publicly available url to be copy/pasted, loaded from a list of files displayed from the audio/MP3 directory in the public s3 bucket / file server, or to be freshly uploaded from the computer to the audio/MP3 directory in the public s3 bucket / file server). URL in the text input is the actual value of the field, placeholder \= “Load MP3 File”. This field is required  
  * An optional FLAC file url (same as mp3 interface, except filtered to audio/FLAC directory in the public s3 bucket / file server). URL in the text input is the actual value of the field, placeholder \= “Load optional FLAC File”.  
  * An optional WAV file URL (same as the mp3 interface, except limited to the audio/WAV directory in the public s3 bucket / file server). URL in the text input is the actual value of the field, placeholder \= “Load optional FLAC File”.  
  * Lyrics (string / textarea)  
  * A transcript file (file loader/uploader / text field combo that allows a publicly available url to be copy/pasted, loaded from a list of files displayed from the audio/transcript/VTT directory in the public s3 bucket / file server, or uploaded into the audio/transcript/VTT folder from a file on the computer)  
  * The transcript files are .vtt files that can be used to display lyrics in time to the music played on the desktop, but also to create closed captions on any music videos/mp4s.  
  * a text description (string / textarea).  
  * an optional write date (timestamp).  
  * an optional release date (timestamp).  
  * An optional set of background graphics to be displayed behind song when it is played in a cinematic player (file loader/uploader / text field combo that allows a publicly available url to be copy/pasted, loaded from a list of image files displayed from the media/images/ directory in the public s3 bucket / file server).  
    * When a file is uploaded to /media/images/, a smaller copied version of the file needs to be saved in the /media/images/thumbnails directory. This file needs to be generated when the file is uploaded, and from that point on, that image, and the thumbnail are connected. If the file is deleted using the interface in the media management page (admin/media endpoint), then the both the file and the thumbnail are deleted together.  
* The editing interface for albums is significantly simpler than the song interface.  
* Albums in albums.json consist of an object whose keys are an album id (6-8 character unique hexadecimal string). The value is an object representing the album data. The following are the properties of the album object:  
  * album name (string).  
  * Album description (string).  
  * Song list (list of song ids, which are strings).  
  * Album cover (string/url to image. Use a file loader/uploader / text field combo that allows a publicly available url to be copy/pasted, loaded from a list of image files displayed from the media/images/ directory in the public s3 bucket / file server).

## **4\. Live and Calendar**

* Upcoming-show list \- Front page. The rest are links  
* Calendar menu item: Traditional calendar view  
* Past Shows menu item: Past-performance archive in list form  
* Book menu item: SEND TO MENU ITEM 8\. MESSAGING AND CONTACT

**5\. Videos**

* Links to Youtube channel, embedded in the page. Probably in an appealing grid format.  
* Like all the other features, this should be disableable in the admin section.

## **6\. Store**

* Custom Shopify-powered storefront, to include the following:  
* Printful apparel and accessories  
* On-demand CDs via Discmasters  
* On-demand vinyl via Elastic Stage  
* Digital music through Bandcamp “If you'd like to support us”  
* Note: this portion of the integration should be treated as a todo feature, to be incorporated before the other items marked “later” or “to be incorporated later”. If the core functionality is to be v0.0.1, then the store should be a v0.0.2, while the later items are later versions.

## **7\. Community \- TO BE INCORPORATED LATER**

* Discord community  
* Hosted Discourse/phpBB forum  
* Fully native website community  
* Artist announcements  
* General discussion  
* Song/album discussions  
* Fan artwork and cover performances  
* Musician collaboration area  
* Show meetups  
* Polls and voting  
* Listening parties  
* Member profiles and badges  
* Moderation/reporting tools

## **8\. Messaging and Contact**

* CONTACT: Email link  
* BUSINESS CONTACT: Business contact form  
* BOOK: Booking inquiry form  
* Member-to-artist messaging \- LATER  
* Member-to-member private messages \- LATER  
* Real-time group chat \- LATER  
* Artist announcements \- LATER  
* Customer-support messaging \- LATER  
* On-site notifications \- LATER

## **9\. Membership \- TO BE INCORPORATED LATER**

* Free accounts  
* Paid supporting membership  
* VIP/founding membership  
* Community access  
* Exclusive downloads  
* Demos and alternate mixes  
* Lossless audio files  
* Tabs and songbooks  
* Early release access  
* Private posts and videos  
* Livestreams/listening parties  
* Store discounts  
* Ticket presales  
* Members-only merchandise

## **10\. Support \- If you'd like to help**

* Buy music \- Bandcamp, shopify store CD, Vinyl sections  
* Buy merchandise \- Shopify store merch section  
  * Note: store information doesn’t yet exist, nor has it been decided that shopify will be the integration we go with. Integration should not be welded to shopify, but to an adapter, in case we change or choose another vendor.  
* Paid membership \- Later  
* Patreon https\://www\.patreon.com/rhlproject?utm\_campaign=creatorshare\_creator  
* PayPal \- still need to get accounts, implement placeholder functionality to handle payments  
* Venmo \- still need to get accounts, implement placeholder functionality to handle payments  
* Join the emailing list

## **11\. Press/EPK**

* Short and long biographies  
* Promotional photographs  
* Representative tracks \- embedded music player  
* Featured videos \- embedded YT videos  
* Technical rider  
* Booking information  
* Download-all press package

## **12\. Sitewide Features**

* Search  
  * There should be a static file containing an index of the website’s contents with associated words and terms. When the search is used, the searched terms and phrases should be matched against references in this file based on how relevant they are.  
  * This file should be extended/regenerated when new content is added to the website by admins.  
  * If there is a more robust method for maintaining robust search parameters, and implementing such a system, I am open to using it, but there should be a discussion and confirmation first.  
* Persistent music player  
  * Music player should be an mp3 player that stores the track file and progress every second, stores them in cookies, and reloads them if they are set on every page.  
  * The player interface should be tied to a user-defined playlist that can be added to by buttons on each displayed audio track on the site. When clicked, these are added to a list that is loaded into on each page when the song is. These should allow the user to jump from song to song in their list by pushing the jump forward or jump backward buttons. Progress should be kept only for the current song, and the current song should be saved as its own cookie.  
  * Autoplay should be a field stored in the site options.  
* Member login \- LATER  
* Mailing-list signup  
  * In the footer.  
* Social/streaming links  
  * In the footer.  
* Light/dark presentation  
  * Togglable option–either in the header, or in a dropdown menu signified by a gear as the site options.  
* Album-specific visual themes  
  * These need to be explicitly created on a case-by-case basis.  
  * The design of the website should be saved as “themes” and be selectable on the admin interface. These themes are created by AI, according to a prompt that this worker should generate, in conjunction with the instructions of the artist. This will take the form of a separate work prompt specifying a new theme is to be created.  
* Changeable photographic logo fills  
  * There should be a version of the logo that is an svg mask over an image that is chosen and positioned via admin interface. When activated, this logo should take the place of the ordinary logo, and the selected image should be masked out by the given svg data.  
* Mobile/installable web app  
  * LATER  
* Accessibility controls  
  * I’m not sure which specific controls should be incorporated. So I would appreciate the generation of a list of suggestions.  
* Analytics  
  * Again, there are plenty of 3rd party integrations available. I would like an evaluation of each before any is selected.  
  * The best procedure is to treat this as a future feature that should allow 3rd party analytics platforms to plug into the website. Without understanding which analytics this site needs to keep track of, there should be a simple adapter layer implemented that can be extended to interface with multiple different analytics engines. No new database tables or active functionality should be implemented. But the application should be easily extensible, and adaptable to multiple different analytics platforms.  
* Artist-friendly content manager  
  * I am not certain what this feature refers to, but my assumption is that there should be an interface for every content type, as I mentioned before.  
* Privacy, store, and community policies  
  * These are legal text that should be supplied by a legal or corporate representative.  
  * But there should be boilerplate agreement text that provides a basic set of 
