// The moods the recorder walks a person through, each with words to read and how to read them.
//
// A clip is 15 to 28 seconds of one person in one mood. Each set of words takes
// about half a minute read at an easy pace, so the best stretch can be chosen from it.
// The engine clones whatever it hears: the room, the breath, the way a line ends.
// So every direction asks for a quiet before the first word and after the last.

export type Mood = {
  /** The name a script uses: `NARRATOR[excited]: …`. Lower case, joined by hyphens. */
  id: string;
  title: string;
  /** One line on when a script would use it. */
  use: string;
  /** How to read it. */
  direction: string;
  words: string;
  /** A short line to hear the voice say, once its clip is made. */
  hear: string;
  /** Not one of the moods the recorder suggests, but one somebody added. */
  own?: boolean;
};

export const MOODS: Mood[] = [
  {
    id: 'neutral',
    title: 'Neutral',
    use: 'Every line that names no mood. Record this one first.',
    direction:
      'Talk the way you would explain something to a friend across a table: relaxed, clear, interested. Not a reading voice, and not a performance.',
    words:
      'Here is how it works. You write down who is talking and what they say, the way you would write a play. ' +
      'Then the engine reads it, finds a voice for every part, and puts the whole scene together. ' +
      'If a line comes out wrong, you change the words and make it again. ' +
      'It takes a minute to learn, and after that it mostly gets out of your way. ' +
      'That is really all there is to it.',
    hear: 'Here is how it works, in about a minute.',
  },
  {
    id: 'excited',
    title: 'Excited',
    use: 'Good news, a reveal, the line that makes people lean in.',
    direction:
      'You have something great to show somebody and you cannot wait. Smile while you read. Quicker and brighter, but keep every word clear: excited, not shouting.',
    words:
      'Okay, you have to see this. We tried it this morning and it just worked, the first time. ' +
      'I typed out a little scene, two people talking, rain outside, a knock at the door, and a minute later I was listening to it. ' +
      'Honestly, I laughed out loud. ' +
      'And the best part is that anybody can do it. ' +
      'Come over here, let me show you.',
    hear: 'Okay, you have to see this. It just worked!',
  },
  {
    id: 'warm',
    title: 'Warm',
    use: 'Welcomes, thank-yous, the end of a story.',
    direction:
      'Somebody you like has just walked in. Slower than neutral, a little lower, with a smile you can hear. Let the sentences breathe.',
    words:
      'It is really good to see you. Come in, sit down, there is coffee if you want some. ' +
      'I was hoping you would make it tonight. ' +
      'A lot has happened since the last time we talked, and most of it is good news. ' +
      'Take your time, there is no rush at all. ' +
      'I am just glad you are here.',
    hear: 'It is really good to see you. Come in.',
  },
  {
    id: 'firm',
    title: 'Firm',
    use: 'Instructions, decisions, the line that settles it.',
    direction:
      'You have decided, and you are telling people what happens next. Even and certain. Land the end of every sentence; do not let it trail up.',
    words:
      'Here is the plan. We ship on Friday, and nothing new goes in before then. ' +
      'Every change gets a review, and every review gets an answer the same day. ' +
      'If something breaks, we fix it first and talk about it after. ' +
      'I know it is a lot. ' +
      'We can do this, and we are going to.',
    hear: 'Here is the plan. We ship on Friday.',
  },
  {
    id: 'tender',
    title: 'Tender',
    use: 'Comfort, something hard to say, a quiet moment.',
    direction:
      'You are talking to somebody who is having a hard day. Soft and slow, close to the microphone, but still a speaking voice and not a whisper.',
    words:
      'Hey. It is okay. You do not have to have it all figured out tonight. ' +
      'You did more today than you think you did, and that counts. ' +
      'Get some sleep, and we will look at it again in the morning, together. ' +
      'I am not going anywhere. ' +
      'It is going to be all right.',
    hear: 'Hey. It is okay. We will figure it out together.',
  },
  {
    id: 'whisper',
    title: 'Whisper',
    use: 'Secrets, asides, a scene where somebody might hear.',
    direction:
      'Somebody is asleep in the next room. A real whisper, a hand’s width from the microphone. It will be quiet: that is fine, the recorder measures it.',
    words:
      'Shh, listen. Did you hear that? ' +
      'I think it came from upstairs, in the attic. ' +
      'Stay right behind me, and do not step on the third stair, it creaks. ' +
      'If anything moves, we come straight back down. ' +
      'Okay. Ready? Let us go.',
    hear: 'Shh. Did you hear that? It came from the attic.',
  },
];

/** A mood somebody adds of their own: the words are theirs, or a plain set to read in it. */
export function ownMood(id: string, words?: string): Mood {
  return {
    id,
    title: id.replace(/-/g, ' ').replace(/^./, (first) => first.toUpperCase()),
    use: 'A mood of your own.',
    direction: `Read it ${id.replace(/-/g, ' ')}, the way you would want a script to sound when it asks for that. One mood for the whole take.`,
    words:
      words?.trim() ||
      'Here is how it works. You write down who is talking and what they say, the way you would write a play. ' +
        'Then the engine reads it, finds a voice for every part, and puts the whole scene together. ' +
        'If a line comes out wrong, you change the words and make it again. ' +
        'That is really all there is to it.',
    hear: 'Here is how it works.',
    own: true,
  };
}

export const NAME = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
