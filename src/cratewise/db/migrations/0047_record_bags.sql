-- 0047_record_bags (D-132): the genres the user packs their music into. A bag can lie below a wider
-- genre ("House" below "Electronic"): what descends from what stays, the bag is where the user
-- starts to look. The maps take their colours from the bags.
ALTER TABLE genres ADD COLUMN bag INTEGER NOT NULL DEFAULT 0 CHECK (bag IN (0, 1));
